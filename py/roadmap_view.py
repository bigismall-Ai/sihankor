#!/usr/bin/env python3
"""路线现算视图（roadmap view）——三层活账现算一页路线：账变视图变，账不动视图不动（只读，零写回流）。

用法：
    sih roadmap-view                # stdout 单页 markdown（末行附单行 JSON 回执）
    sih roadmap-view --out <path>   # 同页落盘到指定路径（只写该位，绝不碰三账）
退出码：0＝现算成立；1＝fail-closed（候办账链验不过，拒给任何读数）；2＝用法错。

宪法（2026-11-28 立项，工单 WORKORDER-b67）：本件是视图不是文档——每次渲染从三层
活账现算，账变视图变、账不动视图不动，没有需要人维护的内容，故无从腐烂。三铁律：
  确定＝同账态两渲字节同（无渲染时刻、无随机、一切遍历显式排序）；
  不回流＝只读三账，绝不写它们（--out 只写调用者指定位）；
  不编造＝账上没有的如实标「缺」，绝不推测（候选节只列账上实有项，只列不排序）。

数据源（三账，全只读）：
  1. 候办账  <工作区>/.backlog/events.ndjson——append-only 哈希链，行 prev＝上一行
             落盘字节（含尾换行）的 sha256，首行 prev＝64 个 0（与候办账工具同口径）；
  2. 批件史  <工作区>/rigs/WORKORDERS/*.md＋rigs 下 out-<批>.md／DONE-<批>.txt；
  3. 事实层  本仓 gate_ledger 账末行＋执法登记册（enforcement-registry 数据件）
             四态（[schema].statuses 闭集）＋stats 只读接口＋工作区 experiments 下
             REPORT-*.md 最新件。
域分组判据住键 roadmap_domains 的伴随数据件（改分组＝改数据件，渲染器一字不动）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from boot import repo_root as _boot_repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = _boot_repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（--repo 换根时经它取键）

TOOL = "roadmap-view"
DOMAINS_FILE = "roadmap-domains.toml"
#: 账件后缀（从在册账本键派生；本件裸文件名只写基名，后缀不写布局字面）。
ACCT_SUFFIX = os.path.splitext(PATHS.rel("gate_ledger"))[1]
#: 候办账件名（工作区根下的裸文件名；工作区树不在仓内，目录由向上找锚定）。
BACKLOG_LEDGER_NAME = "events" + ACCT_SUFFIX
#: 工作区镜像位（段名由逻辑键给：工作区 experiments 与本仓 experiments 同段名）。
WORKORDERS_REL = PATHS.rel("experiments", "rigs", "WORKORDERS")
REPORTS_REL = PATHS.rel("experiments")
CHAIN_GENESIS = "0" * 64
ITEM_ADDED = "item.added"
ITEM_CLOSED = "item.closed"
DOT = "缺"
PASS_FAILCLOSED = 1
PASS_USAGE = 2
ITEM_ID_RE = re.compile(r"P-\d+")
BATCH_NUM_RE = re.compile(r"^b(\d+)([a-z0-9-]*)$")


# ── 位（路径解析全机械：仓根＝bootstrap 判；工作区＝向上找含候办账的祖先） ──

def repo_root() -> Path:
    return ROOT


def _paths_for(root: Path):
    """按根取逻辑句柄：仓根用本件句柄；--repo 换根时复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


def find_workspace(start: Path) -> Path | None:
    """向上找第一个含 .backlog/events.ndjson 的祖先（候办账锚）。找不到＝None（标缺）。"""
    for cand in (start, *start.parents):
        if (cand / ".backlog" / BACKLOG_LEDGER_NAME).is_file():
            return cand
    return None


# ── 候办账（读面与候办账工具 ledger.py 同口径：链验逐行复算） ────────────────

def _line_digest(raw: bytes) -> str:
    """一行落盘字节（含尾换行）的 sha256 hex——链字段与验链共用这一个实现。"""
    return hashlib.sha256(raw + b"\n").hexdigest()


def read_backlog(path: Path | None) -> dict:
    """读候办账读数。账件不在＝可读缺（标缺不拒读）；链验不过＝poisoned（整页拒读）。"""
    face = {
        "path": str(path) if path is not None else "",
        "present": False, "mtime": None, "bytes": 0, "rows": 0,
        "bad_lines": [], "chain_ok": True, "chain_head": None,
        "seq_ok": True, "last_at": None,
        "added": 0, "closed": 0, "open_items": [], "poisoned": False,
        "problems": [],
    }
    if path is None or not path.is_file():
        face["problems"].append("账件不在盘（" + (str(path) if path is not None else "路径未解析") + "）")
        face["poisoned"] = False
        return face
    try:
        st = os.stat(path)
        data = path.read_bytes()
    except OSError as exc:
        face["problems"].append("账读不动：" + (exc.strerror or str(exc)))
        return face
    face["present"] = True
    face["mtime"] = int(st.st_mtime)
    face["bytes"] = st.st_size
    lines = data.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    face["rows"] = len(lines)
    added_first: dict[str, dict] = {}
    closed_first: dict[str, dict] = {}
    expected_prev = CHAIN_GENESIS
    seq_expected = 1
    for idx, raw in enumerate(lines, start=1):
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            obj = None
        if not isinstance(obj, dict) or not all(
                k in obj for k in ("seq", "at", "type", "prev")):
            face["bad_lines"].append(idx)
        else:
            if obj.get("prev") != expected_prev:
                face["chain_ok"] = False
            if obj.get("seq") != seq_expected:
                face["seq_ok"] = False
            seq_expected = obj.get("seq") + 1 if isinstance(obj.get("seq"), int) else seq_expected
            iid = obj.get("id")
            etype = obj.get("type")
            if etype == ITEM_ADDED and isinstance(iid, str) and iid not in added_first:
                added_first[iid] = obj
            elif etype == ITEM_CLOSED and isinstance(iid, str) and iid not in closed_first:
                closed_first[iid] = obj
            face["last_at"] = obj.get("at")
        expected_prev = _line_digest(raw)
    face["chain_head"] = _line_digest(lines[-1]) if lines else None
    face["added"] = len(added_first)
    face["closed"] = len(closed_first)
    if face["bad_lines"] or not face["chain_ok"] or not face["seq_ok"]:
        face["poisoned"] = True
        if face["bad_lines"]:
            face["problems"].append("坏行行号：" + "、".join(map(str, face["bad_lines"])))
        if not face["chain_ok"]:
            face["problems"].append("链验不过：某行 prev 与上一行落盘字节摘要对不上（既有行被改写或重排）")
        if not face["seq_ok"]:
            face["problems"].append("seq 断：可解析行不再从 1 起严格加一")
    opens = [iid for iid in added_first if iid not in closed_first]
    opens.sort(key=lambda iid: int(iid.split("-")[1]) if iid.split("-")[1].isdigit() else 0)
    face["open_items"] = [
        {
            "id": iid,
            "title": added_first[iid].get("title") or "",
            "note": added_first[iid].get("note") or "",
            "refs": [r for r in (added_first[iid].get("refs") or []) if isinstance(r, str)],
        }
        for iid in opens
    ]
    return face


# ── 批件史（WORKORDERS 命名惯例 bNN 序；收工读数＝DONE 或 out 任一在盘） ─────

def read_workorders(wo_dir: Path | None, rigs_dir: Path | None) -> dict:
    face = {
        "dir": str(wo_dir) if wo_dir is not None else "",
        "present": False, "count": 0, "mtime_max": None, "agg_sha": None,
        "batches": [], "nonnumbered": [], "problems": [],
    }
    if wo_dir is None or not wo_dir.is_dir():
        face["problems"].append("工单目录不在盘")
        return face
    face["present"] = True
    files = sorted(wo_dir.glob("WORKORDER-*.md"))
    agg = hashlib.sha256()
    for p in files:
        try:
            data = p.read_bytes()
            mtime = int(os.stat(p).st_mtime)
        except OSError as exc:
            face["problems"].append(p.name + " 读不动：" + (exc.strerror or str(exc)))
            continue
        agg.update(hashlib.sha256(p.name.encode("utf-8") + data).digest())
        face["count"] += 1
        face["mtime_max"] = max(face["mtime_max"] or 0, mtime)
        slug = p.name[len("WORKORDER-"):-len(".md")]
        m = BATCH_NUM_RE.match(slug)
        row = {
            "slug": slug,
            "num": int(m.group(1)) if m else None,
            "wo_path": str(p), "wo_mtime": mtime, "wo_rows": data.count(b"\n"),
            "done_at": _find_marker(rigs_dir, "DONE-" + slug.upper() + ".txt"),
            "out_at": _find_marker(rigs_dir, "out-" + slug + ".md"),
        }
        if m is None:
            face["nonnumbered"].append(row)
        else:
            face["batches"].append(row)
    face["agg_sha"] = agg.hexdigest()[:16] if files else None
    face["batches"].sort(key=lambda r: r["num"])
    face["nonnumbered"].sort(key=lambda r: r["slug"])
    return face


def _find_marker(rigs_dir: Path | None, name: str) -> str | None:
    """收工读数寻件：rigs 根一件，各 rig 子目录一件（深度一，字典序取先）。"""
    if rigs_dir is None or not rigs_dir.is_dir():
        return None
    cands = [rigs_dir / name]
    cands.extend(sorted(d / name for d in rigs_dir.iterdir() if d.is_dir()))
    for c in cands:
        if c.is_file():
            return str(c)
    return None


# ── 事实层（仓内台账／登记册＋工作区 REPORT 扫描；全只读） ────────────────────

def read_gate_ledger(path: Path | None) -> dict:
    face = {"present": False, "mtime": None, "rows": 0, "last": None, "problems": []}
    if path is None or not path.is_file():
        face["problems"].append("台账件不在盘")
        return face
    try:
        st = os.stat(path)
        data = path.read_bytes()
    except OSError as exc:
        face["problems"].append("台账读不动：" + (exc.strerror or str(exc)))
        return face
    face["present"] = True
    face["mtime"] = int(st.st_mtime)
    face["rows"] = data.count(b"\n")
    for raw in reversed(data.split(b"\n")):
        if not raw.strip():
            continue
        try:
            face["last"] = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            face["problems"].append("末行不是合法 JSON")
        break
    return face


def read_registry(repo: Path) -> dict:
    """登记册读数：①四态现算（[schema].statuses 闭集逐行点数）②stats 只读接口回执。"""
    face = {"toml_path": str(_paths_for(repo).join("core_law", "enforcement-registry.toml")),
            "mtime": None, "sha16": None, "statuses": [], "counts": {},
            "rows_total": None, "stats": None, "problems": []}
    toml_path = Path(face["toml_path"])
    if not toml_path.is_file():
        face["problems"].append("登记册件不在盘")
        return face
    try:
        data = toml_path.read_bytes()
        doc = tomllib.loads(data.decode("utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        face["problems"].append("登记册读不动：" + str(exc))
        return face
    face["mtime"] = int(os.stat(toml_path).st_mtime)
    face["sha16"] = hashlib.sha256(data).hexdigest()[:16]
    statuses = doc.get("schema", {}).get("statuses")
    rows = doc.get("entry")
    if isinstance(statuses, list) and all(isinstance(s, str) for s in statuses):
        face["statuses"] = list(statuses)
        counts = {s: 0 for s in statuses}
        if isinstance(rows, list):
            face["rows_total"] = len(rows)
            for r in rows:
                s = r.get("status") if isinstance(r, dict) else None
                if isinstance(s, str) and s in counts:
                    counts[s] += 1
                else:
                    face["problems"].append("有登记行状态不在册上闭集：" + repr(s))
        face["counts"] = counts
    else:
        face["problems"].append("登记册缺 [schema].statuses 闭集")
    try:
        # R84.5：键缺即红、不兜底——查不到登记键就把「键缺」记成页面问题（红），
        # 不拿别的路径或 None 顶上去。负例见 runtime/tests/test_b67_roadmap_view.py。
        script = _paths_for(repo).get("enforcement_registry_src")
    except pathreg.PathregError as exc:
        script = None
        face["problems"].append("stats 面缺登记键（键缺即红，不兜底）：" + str(exc))
    try:
        if script is None:
            raise FileNotFoundError("stats 面缺登记键（键缺即红，不兜底）")
        proc = subprocess.run(
            [sys.executable, str(script), "stats"],
            cwd=str(repo), capture_output=True, text=True, timeout=300)
        tail = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()]
        if proc.returncode != 0 or not tail:
            face["problems"].append("stats 接口不绿（rc=" + str(proc.returncode) + "）")
        else:
            receipt = json.loads(tail[-1])
            face["stats"] = receipt.get("detail")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        face["problems"].append("stats 接口读不动：" + str(exc))
    return face


def scan_reports(roots: list[Path], limit: int) -> dict:
    """REPORT-*.md 扫描（声明根各一层子目录，确定性排序），取最新 limit 件。"""
    face = {"found": [], "latest": [], "problems": []}
    seen: set[Path] = set()
    for root in roots:
        if root is None or not root.is_dir():
            continue
        gens = [root.glob("REPORT-*.md")]
        gens.extend(d.glob("REPORT-*.md")
                    for d in sorted(root.iterdir()) if d.is_dir())
        for gen in gens:
            for p in sorted(gen):
                if p in seen or not p.is_file():
                    continue
                seen.add(p)
                try:
                    st = os.stat(p)
                    data = p.read_bytes()
                except OSError:
                    continue
                head = ""
                for ln in data.decode("utf-8", errors="replace").splitlines():
                    if ln.startswith("#"):
                        head = ln.strip()
                        break
                face["found"].append({
                    "path": str(p), "mtime": int(st.st_mtime),
                    "rows": data.count(b"\n"), "heading": head,
                })
    face["found"].sort(key=lambda r: (-r["mtime"], r["path"]))
    face["latest"] = face["found"][:limit]
    return face


def read_head(repo: Path) -> str | None:
    try:
        proc = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=30)
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


# ── 域分组（判据全住键 roadmap_domains 的伴随数据件；本段只求值） ───────────────

def load_domain_rules(repo: Path) -> dict:
    # 域分组册是本件的伴随件（住本设备模块目录——键 toolkit_devices），与 --repo 换根无关。
    rules_path = PATHS.get("roadmap_domains")
    with open(rules_path, "rb") as fh:
        doc = tomllib.load(fh)
    domains = [
        {
            "name": d["name"],
            "method": d.get("method") or "match",
            "seed_any": list(d.get("seed_any") or []),
            "refs_prefix": list(d.get("refs_prefix") or []),
            "title_any": list(d.get("title_any") or []),
        }
        for d in doc.get("domain", [])
    ]
    debt = list(doc.get("debt", {}).get("markers") or [])
    return {"domains": domains, "debt_markers": debt,
            "path": str(rules_path)}


def group_open_items(open_items: list[dict], rules: dict) -> dict:
    """活项分组。返回 {域名: [item]}；未命中任何域的落「未归类」。

    组序＝数据件声明序（未归类恒最后）；组内保持账上项号序（入参已序）。
    seed-chain 域：种子（标题/引证/注任一含 seed_any）＋续链闭包（引证里出现
    线内成员项号即同线，账上自己的续接指针，机械跟随至不动点）。
    """
    assigned: dict[str | None, str] = {}
    seed_ids: set[str] = set()
    for d in rules["domains"]:
        if d["method"] != "seed-chain":
            continue
        for it in open_items:
            blob = it["title"] + "\n" + it["note"] + "\n" + " ".join(it["refs"])
            if any(w in blob for w in d["seed_any"]):
                seed_ids.add(it["id"])
    line_ids = set(seed_ids)
    changed = True
    while changed:
        changed = False
        for it in open_items:
            if it["id"] in line_ids:
                continue
            mentioned = set(ITEM_ID_RE.findall(" ".join(it["refs"])))
            if mentioned & line_ids:
                line_ids.add(it["id"])
                changed = True
    for it in open_items:
        if it["id"] in line_ids:
            for d in rules["domains"]:
                if d["method"] == "seed-chain":
                    assigned[it["id"]] = d["name"]
                    break
            continue
        hit = None
        for d in rules["domains"]:
            joined_refs = " ".join(it["refs"])
            if any(p in joined_refs for p in d["refs_prefix"]):
                hit = d["name"]
                break
            if any(w in it["title"] for w in d["title_any"]):
                hit = d["name"]
                break
        assigned[it["id"]] = hit  # None＝未归类
    groups: dict[str, list[dict]] = {}
    for d in rules["domains"]:
        groups[d["name"]] = []
    groups["未归类"] = []
    for it in open_items:
        name = assigned[it["id"]]
        groups[name if name is not None else "未归类"].append(it)
    return groups


def debt_items(open_items: list[dict], markers: list[str]) -> list[dict]:
    """未还债：活项标题或注含任一债记号；命中记号一并带回（机械，不猜）。"""
    out = []
    for it in open_items:
        blob = it["title"] + "\n" + it["note"]
        hits = [m for m in markers if m in blob]
        if hits:
            out.append({"item": it, "hits": hits})
    return out


# ── 渲染（全部固定模板文字＋账面读数；禁渲染时刻、禁随机） ────────────────────

def _short(s: str | None, n: int = 12) -> str:
    return (s[:n] if isinstance(s, str) and s else DOT)


def _kv_missing(why: list[str] | None) -> str:
    return DOT + ("（" + "；".join(why) + "）" if why else "")


def render_failclosed(problems: list[str]) -> str:
    out = [
        "# 路线现算视图（roadmap view）——fail-closed 拒读",
        "",
        "候办账链验不过，本页拒绝给出任何账面读数：",
    ]
    out.extend("- " + p for p in problems)
    out += [
        "",
        "按防腐三铁律：不编造（不给可能被篡改的账面内容）、不回流（账一个字节未动）、",
        "确定（修账重渲即复现本判定）。请先修账，再重渲。",
        "",
    ]
    return "\n".join(out)


def render(state: dict) -> str:
    out: list[str] = []
    bl, wo, gl, reg, rep = (state["backlog"], state["workorders"],
                            state["gate_ledger"], state["registry"], state["reports"])
    head_sha = state["head"]
    out += [
        "# 路线现算视图（roadmap view）",
        "",
        "本页由三层活账现算：账变视图变、账不动视图不动——视图不是文档，没有需要人维护的内容，故无从腐烂。",
        "防腐三铁律：确定（同账态两渲字节同）／不回流（只读三账，绝不写它们）／不编造（账上没有的如实标「" + DOT + "」，绝不推测）。",
        "域分组与债记号判据住数据件（键 `roadmap_domains`，裸名 " + DOMAINS_FILE + "；改分组＝改数据件，渲染器一字不动）；分节承 2026-11-28 立项宪章。",
        "",
        "## 一、现在在哪",
        "",
    ]
    if head_sha:
        out.append("- HEAD：" + _short(head_sha) + "（全串 " + head_sha + "）")
    else:
        out.append("- HEAD：" + DOT + "（本仓无 .git——HEAD 以归并仓为准）")
    if gl["present"] and isinstance(gl["last"], dict):
        last = gl["last"]
        gates = last.get("gates") if isinstance(last.get("gates"), dict) else {}
        reds = [k for k, v in gates.items() if v != "ok"]
        oks = len(gates) - len(reds)
        out.append(
            "- 门禁台账末行（" + PATHS.rel("gate_ledger") + " 只读）：末跑 "
            + str(last.get("ts", DOT)) + "｜commit " + _short(last.get("commit"))
            + "｜dirty=" + str(last.get("dirty")) + "｜" + str(oks) + " 绿／"
            + str(len(reds)) + " 红" + ("｜红门：" + "、".join(reds) if reds else "")
            + "｜gates_sha=" + str(last.get("gates_sha", DOT)))
    else:
        out.append("- 门禁台账末行：" + _kv_missing(gl["problems"]))
    if reg["statuses"]:
        c = reg["counts"]
        out.append(
            "- 执法登记册四态现算（" + PATHS.rel("core_law", "enforcement-registry.toml") + "，[schema].statuses 闭集）："
            + "｜".join(s + " " + str(c.get(s, 0)) for s in reg["statuses"])
            + "（登记行共 " + str(reg["rows_total"]) + "）")
    else:
        out.append("- 执法登记册四态现算：" + _kv_missing(reg["problems"]))
    if isinstance(reg["stats"], dict):
        out.append("- 执法登记册 stats 只读接口回执：" + json.dumps(
            reg["stats"], ensure_ascii=False, sort_keys=True))
    else:
        # 键缺即红：原因照实带上（不兜底、不编回执）。
        reason = next((pr for pr in reg.get("problems", []) if "键缺即红" in pr), "")
        out.append("- 执法登记册 stats 只读接口：" + DOT + "（回执不可得）"
                   + (("｜" + reason) if reason else ""))
    if rep["latest"]:
        out.append("- 最新 REPORT（工作区 experiments 扫描面，按 mtime 新→旧，至多 "
                   + str(state["reports_limit"]) + " 件）：")
        for r in rep["latest"]:
            out.append("  - " + r["path"] + "｜mtime " + str(r["mtime"])
                       + "｜" + str(r["rows"]) + " 行｜首行：" + (r["heading"] or DOT))
    else:
        out.append("- 最新 REPORT：" + DOT + "（本地盘 experiments 扫描面未见 REPORT-*.md）")
    out += ["", "## 二、在跑（无收工读数的批）", ""]
    out.append("判法（固定）：收工读数＝rigs 下 DONE-<批>.txt（收工标记）或 out-<批>.md（完工报告）"
               "任一在盘；两件皆无＝无收工读数。进程面不进本节（非账面，且会破确定律）。")
    out.append("")
    if not wo["present"]:
        out.append("- " + _kv_missing(wo["problems"]))
    else:
        nor = [r for r in wo["batches"] if not r["done_at"] and not r["out_at"]]
        done = [r for r in wo["batches"] if r["done_at"]]
        outonly = [r for r in wo["batches"] if r["out_at"] and not r["done_at"]]
        out.append("- 无收工读数 " + str(len(nor)) + " 件："
                   + ("、".join(r["slug"] + "（工单 mtime " + str(r["wo_mtime"]) + "）"
                                for r in reversed(nor)) or "无"))
        out.append("- 批件史总面：工单 " + str(wo["count"]) + " 件｜bNN 序 "
                   + str(len(wo["batches"])) + "｜收工标记在案 " + str(len(done))
                   + "｜仅完工报告 " + str(len(outonly)) + "｜无收工读数 " + str(len(nor))
                   + "｜非 bNN 序：" + ("、".join(r["slug"] for r in wo["nonnumbered"])
                                       if wo["nonnumbered"] else "无"))
    out += ["", "## 三、候选下一步（候办账活项按域分组）", ""]
    out.append("判法（固定）：活项＝账上有 " + ITEM_ADDED + " 且无 " + ITEM_CLOSED
               + "；组序＝数据件声明序；组内＝账上项号序（非优先序）。只列不排序——排优先级是主编排的职责，不进本视图。")
    out.append("")
    if not bl["present"]:
        out.append("- " + _kv_missing(bl["problems"]))
    elif bl["poisoned"]:
        out.append("- " + DOT + "（链验不过——本节拒给读数）")
    else:
        rules = state["rules"]
        groups = state["groups"]
        out.append("活项共 " + str(len(bl["open_items"])) + " 条（added "
                   + str(bl["added"]) + "／closed " + str(bl["closed"])
                   + "；判据件 " + rules["path"] + "）。")
        out.append("")
        for name in list(groups):
            items = groups[name]
            out.append("### " + name + "（" + str(len(items)) + "）")
            out.append("")
            if items:
                out.extend("- " + it["id"] + "：" + it["title"] for it in items)
            else:
                out.append("-（无）")
            out.append("")
    out += ["## 四、未还债（活项中带债记号的）", ""]
    out.append("判法（固定）：债记号＝数据件 [debt] markers（"
               + "、".join(state["rules"]["debt_markers"]) + "）；命中面＝标题＋注。")
    out.append("")
    if not bl["present"]:
        out.append("- " + _kv_missing(bl["problems"]))
    elif bl["poisoned"]:
        out.append("- " + DOT + "（链验不过——本节拒给读数）")
    else:
        debts = state["debts"]
        if debts:
            out.extend("- " + d["item"]["id"] + "：" + d["item"]["title"]
                       + "（命中：" + "、".join(d["hits"]) + "）" for d in debts)
        else:
            out.append("-（无——当前活项账面无带债记号者）")
    out += ["", "## 五、腐烂哨（本页源指针与健康自检）", ""]
    if bl["present"]:
        out.append("- 候办账 " + bl["path"] + "：mtime " + str(bl["mtime"])
                   + "｜bytes " + str(bl["bytes"]) + "｜rows " + str(bl["rows"])
                   + "（added 项 " + str(bl["added"])
                   + "／closed 项 " + str(bl["closed"]) + "）｜链头 "
                   + (bl["chain_head"][:16] if bl["chain_head"] else DOT)
                   + "｜链验 " + ("过" if bl["chain_ok"] else "不过")
                   + "｜seq " + ("连续" if bl["seq_ok"] else "断")
                   + "｜活项 " + str(len(bl["open_items"])))
    else:
        out.append("- 候办账：" + _kv_missing(bl["problems"]))
    if wo["present"]:
        out.append("- 批件史 " + wo["dir"] + "：件数 " + str(wo["count"])
                   + "｜mtime_max " + str(wo["mtime_max"])
                   + "｜聚合 sha256 " + (wo["agg_sha"] or DOT))
    else:
        out.append("- 批件史：" + _kv_missing(wo["problems"]))
    reg_bits = []
    if reg["mtime"] is not None:
        reg_bits.append("登记册 toml mtime " + str(reg["mtime"]) + "｜sha256 "
                        + (reg["sha16"] or DOT))
    if gl["present"]:
        reg_bits.append("gate-ledger mtime " + str(gl["mtime"]) + "｜rows "
                        + str(gl["rows"]))
    reg_bits.append("REPORT 扫描命中 " + str(len(rep["found"])) + " 件")
    out.append("- 事实层：" + "｜".join(reg_bits))
    if bl["problems"] and bl["present"]:
        out.extend("  - 账面问题：" + p for p in bl["problems"])
    out.append("- 自检：源缺即该读数「" + DOT + "」；候办账链验不过 ⇒ 本页拒读（fail-closed），不给任何读数。")
    out.append("")
    return "\n".join(out)


# ── 入口 ─────────────────────────────────────────────────────────────────────

def build_state(args: argparse.Namespace) -> dict:
    repo = Path(args.repo).resolve() if args.repo else repo_root()
    ws = Path(args.workspace).resolve() if args.workspace else find_workspace(repo)
    backlog = Path(args.backlog_dir).resolve() if args.backlog_dir else (
        ws / ".backlog" if ws else None)
    backlog_file = backlog / BACKLOG_LEDGER_NAME if backlog else None
    wo_dir = Path(args.workorders_dir).resolve() if args.workorders_dir else (
        ws / WORKORDERS_REL if ws else None)
    rigs_dir = wo_dir.parent if wo_dir is not None else None
    state = {
        "backlog": read_backlog(backlog_file),
        "workorders": read_workorders(wo_dir, rigs_dir),
        "gate_ledger": read_gate_ledger(_paths_for(repo).path("gate_ledger")),
        "registry": read_registry(repo),
        "reports": scan_reports([ws / REPORTS_REL] if ws else [], args.reports_limit),
        "head": read_head(repo),
        "rules": load_domain_rules(repo),
        "reports_limit": args.reports_limit,
    }
    state["groups"] = group_open_items(state["backlog"]["open_items"], state["rules"])
    state["debts"] = debt_items(state["backlog"]["open_items"], state["rules"]["debt_markers"])
    return state


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog=TOOL, add_help=True,
        description="路线现算视图——三层活账现算一页 markdown（只读三账，零写回流）。")
    parser.add_argument("--out", default="", metavar="path", help="页面落盘位（缺省只出 stdout）")
    parser.add_argument("--repo", default="", metavar="dir", help="仓根（缺省＝本件仓根）")
    parser.add_argument("--workspace", default="", metavar="dir", help="工作区根（缺省＝向上找候办账）")
    parser.add_argument("--backlog-dir", default="", metavar="dir", help="候办账目录覆盖（缺省＝<工作区>/.backlog）")
    parser.add_argument("--workorders-dir", default="", metavar="dir", help="工单目录覆盖（缺省＝<工作区>/experiments/rigs/WORKORDERS）")
    parser.add_argument("--reports-limit", type=int, default=3, metavar="n", help="REPORT 最新件数（缺省 3）")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        print(json.dumps({"tool": TOOL, "status": "usage",
                          "detail": "用法见 --help", "forms_pending": []},
                         ensure_ascii=False))
        return PASS_USAGE
    state = build_state(args)
    if state["backlog"]["present"] and state["backlog"]["poisoned"]:
        page = render_failclosed(state["backlog"]["problems"])
        status = "fail-closed"
        code = PASS_FAILCLOSED
    else:
        page = render(state)
        status = "ok"
        code = 0
    if args.out:
        try:
            out_path = Path(args.out)
            if out_path.parent and not out_path.parent.is_dir():
                out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(page)
        except OSError as exc:
            print(json.dumps({"tool": TOOL, "status": "usage",
                              "detail": "落盘位写不动：" + (exc.strerror or str(exc)),
                              "forms_pending": []}, ensure_ascii=False))
            return PASS_USAGE
    sys.stdout.write(page)
    if not page.endswith("\n"):
        sys.stdout.write("\n")
    detail = {"fail_closed": status == "fail-closed",
              "workorders": state["workorders"]["count"]}
    if status == "ok":
        detail["open_items"] = len(state["backlog"]["open_items"])
    print(json.dumps({"tool": TOOL, "status": status, "round": 1,
                      "detail": detail, "forms_pending": []}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

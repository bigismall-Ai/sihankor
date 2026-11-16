#!/usr/bin/env python3
"""任务书闸（taskbook）——派工前 lint 闸＋收口 close 闸，判据住 core/law/taskbook-policy.toml。

用法：
    python3 py/taskbook.py lint <spec.md> [--type 施工|调研|红蓝] [--policy <件>]
    python3 py/taskbook.py close [--worktree <路径>] [--branch <名>] [--base master]
                                 [--baseline <基线红名单件>] [--policy <件>]
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/op/status/violations…）。

判据（住 core/law/taskbook-policy.toml，本件只求值，代码零私设闭集）：
  · 骨架槽位闭集（十节）：逐槽位按标题模式/前言标记认场，按必含要素机械核；
    分型（施工／调研／红蓝）按数据件声明的节差异判——别的型的节不算缺。
  · 反模式四条（只收机械可判的）：唠叨词表／缺执行受阻协议节／考题节无先红标注／
    红蓝书交叉引用（禁词表复用 core/law/redblue-tool.toml，单一事实源）。
  · manual_only 段＝留给主编排人判的语义判据清单：机械面只出提示，不判红。
  · 收口闸五项（close）：分支有提交且 diff 含考题件／考题实跑绿／gates 两趟对照
    （第二趟不劣于基线红名单，基线从参数或台账读，不硬编码）／补笔重渲 diff 空＋handbook --check／
    commit 信息含批号与规范前缀。
  · 只报告不拦截：lint 红不挡派工跑（它是派工前闸，不是运行时闸）；close 不合并。

边界：改判据＝改 core/law/taskbook-policy.toml＋随裁定（RUL taskbook-law），不许在本件私设。
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "core" / "law" / "taskbook-policy.toml"
TOOL = "taskbook"

ANTIPATTERN_KINDS = ("wordlist", "slot_missing", "slot_element", "redblue_cross")
CLOSE_KINDS = ("git_commits", "unittest_discover", "gates_twice", "supplement_check",
                "commit_prefix")


class PolicyError(Exception):
    """政策件不合口径（缺段/越闭集）——fail-closed，调用即拒。"""


def emit(op: str, status: str, detail, code: int, extra: dict | None = None) -> int:
    """末行单行 JSON：tool/op/status 齐（detail 装明细；extra 装顶层键如 violations 列表）。"""
    payload = {"tool": TOOL, "op": op, "status": status, "detail": detail,
               "forms_pending": []}
    if extra:
        payload.update(extra)
    print(json.dumps(payload, ensure_ascii=False))
    return code


# ==========================================================================
# 政策面（判据现读；装载即验）
# ==========================================================================
def load_policy(path: Path = POLICY) -> dict:
    """读政策件并加载即验（失败关闭）：缺段/越闭集即拒。

    校验面：schema 指针齐全／骨架槽位必带 id+label+至少一个认场式／必含要素带 pattern／
    分型 default 在册且各型的必查节都在册／反模式 kind 越闭集即拒／manual_only 非空／
    收口检查项 kind 越闭集即拒。
    """
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"政策件读不了：{exc}") from exc

    schema = doc.get("schema", {})
    for key in ("id", "ruling", "fingerprint_prefix"):
        if not str(schema.get(key, "")).strip():
            raise PolicyError(f"政策件 [schema] 缺 {key}")

    slots = doc.get("skeleton", {}).get("slots", [])
    if not slots:
        raise PolicyError("政策件缺骨架槽位 [skeleton.slots]（空集＝判据没写）")
    slot_ids: set[str] = set()
    for slot in slots:
        sid = str(slot.get("id", "")).strip()
        if not sid:
            raise PolicyError("政策件有骨架槽位缺 id")
        if sid in slot_ids:
            raise PolicyError(f"政策件骨架槽位 id 重复：{sid}")
        slot_ids.add(sid)
        if not str(slot.get("label", "")).strip():
            raise PolicyError(f"政策件槽位 {sid} 缺 label")
        if not slot.get("heading_patterns") and not slot.get("content_markers"):
            raise PolicyError(f"政策件槽位 {sid} 既无标题模式也无前言标记（无从认场）")
        for elem in list(slot.get("required", [])) + list(slot.get("optional", [])):
            if not str(elem.get("id", "")).strip() or not str(elem.get("pattern", "")).strip():
                raise PolicyError(f"政策件槽位 {sid} 的要素缺 id 或 pattern")
            try:
                re.compile(elem["pattern"])
            except re.error as exc:
                raise PolicyError(f"政策件槽位 {sid} 的要素 {elem.get('id')} 正则编译不过：{exc}") from exc
        covered = slot.get("covered_by")
        if covered and not str(covered).strip():
            raise PolicyError(f"政策件槽位 {sid} 的 covered_by 为空串")

    types = doc.get("types", {})
    default = str(types.get("default", "")).strip()
    sets = {str(s.get("type", "")): s for s in types.get("sets", [])}
    if not default or default not in sets:
        raise PolicyError(f"政策件 [types].default={default!r} 不在 types.sets 里")
    for tname, tset in sets.items():
        req = tset.get("required", [])
        if not req:
            raise PolicyError(f"政策件分型 {tname} 的必查节清单为空")
        for sid in req:
            if sid not in slot_ids:
                raise PolicyError(f"政策件分型 {tname} 点名不存在的槽位 {sid}")
    for pos in types.get("positive", []):
        ptype = str(pos.get("type", "")).strip()
        if ptype not in sets:
            raise PolicyError(f"政策件分型信号点名未登记的分型 {ptype}")
        for sid in pos.get("slots", []):
            if sid not in slot_ids:
                raise PolicyError(f"政策件分型信号点名不存在的槽位 {sid}")

    antipatterns = doc.get("antipatterns", [])
    if not antipatterns:
        raise PolicyError("政策件缺反模式清单 [antipatterns]（空集＝没写判据）")
    ap_ids: set[str] = set()
    for ap in antipatterns:
        aid = str(ap.get("id", "")).strip()
        if not aid:
            raise PolicyError("政策件有反模式缺 id")
        if aid in ap_ids:
            raise PolicyError(f"政策件反模式 id 重复：{aid}")
        ap_ids.add(aid)
        kind = str(ap.get("kind", "")).strip()
        if kind not in ANTIPATTERN_KINDS:
            raise PolicyError(f"政策件反模式 {aid} 的 kind={kind!r} 越闭集 {list(ANTIPATTERN_KINDS)}")
        if kind == "wordlist" and not ap.get("words"):
            raise PolicyError(f"政策件反模式 {aid}（wordlist）缺词表")
        if kind in ("slot_missing", "slot_element"):
            sid = str(ap.get("slot", "")).strip()
            if sid not in slot_ids:
                raise PolicyError(f"政策件反模式 {aid} 点名不存在的槽位 {sid}")
        if kind == "redblue_cross" and not str(ap.get("forbidden_source", "")).strip():
            raise PolicyError(f"政策件反模式 {aid}（redblue_cross）缺 forbidden_source")

    manual = doc.get("manual_only", [])
    if not manual:
        raise PolicyError("政策件缺 [manual_only] 段（人判清单必须自声明——空＝没人管人判项）")
    for item in manual:
        for key in ("id", "label", "why", "judge"):
            if not str(item.get(key, "")).strip():
                raise PolicyError(f"政策件 [manual_only] 有条目缺 {key}")

    close = doc.get("close", {})
    for key in ("base_branch", "ledger_path", "exam_globs"):
        if not close.get(key):
            raise PolicyError(f"政策件 [close] 缺 {key}")
    checks = doc.get("close_checks", [])
    if not checks:
        raise PolicyError("政策件缺 [close_checks]（收口闸检查项闭集）")
    seen: set[str] = set()
    for chk in checks:
        cid = str(chk.get("id", "")).strip()
        if not cid:
            raise PolicyError("政策件有收口检查项缺 id")
        if cid in seen:
            raise PolicyError(f"政策件收口检查项 id 重复：{cid}")
        seen.add(cid)
        kind = str(chk.get("kind", "")).strip()
        if kind not in CLOSE_KINDS:
            raise PolicyError(f"政策件收口检查项 {cid} 的 kind={kind!r} 越闭集 {list(CLOSE_KINDS)}")
    return doc


# ==========================================================================
# markdown 面：切节、认槽位
# ==========================================================================
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*$")
# 槽位只认 ## 级节（level 2）：H1 是书名、### 是子节——子节里的词不算节位。
SECTION_LEVEL = 2
# 标题里的编号前缀（中文序号／阿拉伯点号／圈号）先剥掉再匹配节位名。
NUMBER_PREFIX_RE = re.compile(
    r"^(?:[一二三四五六七八九十]+[、.．)）]|[（(]?[0-9]{1,3}[)）]?[、.．]|[①-⑳]|[a-z][)）]|[0-9]{1,3}[)）])\s*")


def section_title(title: str) -> str:
    """剥掉标题的编号前缀，返回可比对的节名。"""
    return NUMBER_PREFIX_RE.sub("", title).strip()


def split_sections(text: str) -> list[dict]:
    """切节：返回 [{level, title, line, body}]（body＝该节到下一个同级或更高级标题之间的正文）。"""
    lines = text.splitlines()
    heads: list[dict] = []
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if m:
            heads.append({"level": len(m.group(1)), "title": m.group(2), "line": i})
    out: list[dict] = []
    for idx, h in enumerate(heads):
        end = len(lines)
        for nxt in heads[idx + 1:]:
            if nxt["level"] <= h["level"]:
                end = nxt["line"]
                break
        out.append({"level": h["level"], "title": h["title"], "line": h["line"],
                    "body": "\n".join(lines[h["line"] + 1:end])})
    return out


def detect_slot(slot: dict, text: str, sections: list[dict]) -> dict:
    """认一个槽位：在不在（在场源＋作用域文本）。判据全在政策件。"""
    matched: list[str] = []
    scope_texts: list[str] = []
    for pat in slot.get("heading_patterns", []):
        for sec in sections:
            if sec["level"] != SECTION_LEVEL:
                continue
            if re.search(pat, section_title(sec["title"])):
                matched.append(f"标题「{sec['title']}」")
                scope_texts.append(f"{sec['title']}\n{sec['body']}")
    marker_hit = False
    for pat in slot.get("content_markers", []):
        if re.search(pat, text):
            marker_hit = True
            break
    if matched:
        scope = "\n".join(scope_texts)
        if str(slot.get("scope", "section")) == "document":
            scope = text          # 全书找（前言块的槽位：必含要素不锁在某一节里）
        return {"present": True, "source": matched[0], "scope": scope, "by": "heading"}
    if marker_hit:
        return {"present": True, "source": "前言标记", "scope": text, "by": "marker"}
    return {"present": False, "source": "", "scope": text, "by": ""}


# ==========================================================================
# 分型
# ==========================================================================
def resolve_type(policy: dict, text: str, slots_found: dict[str, dict], override: str | None) -> dict:
    """认型：显式声明 → 数据件信号自动认 → 缺省。返回 {type, how, skipped[]}。"""
    types = policy.get("types", {})
    sets = {str(s.get("type", "")): s for s in types.get("sets", [])}
    default = str(types.get("default", "")).strip()

    if override:
        if override not in sets:
            return {"type": None, "how": "越界", "skipped": []}
        return {"type": override, "how": "命令行指定", "skipped": []}

    declared = re.search(r"类型[：:]\s*([一-鿿]{2,4})", text)
    if declared and declared.group(1) in sets:
        return {"type": declared.group(1), "how": "书内声明", "skipped": []}

    for pos in types.get("positive", []):
        ptype = str(pos.get("type", "")).strip()
        hit = ""
        for sid in pos.get("slots", []):
            if slots_found.get(sid, {}).get("present"):
                hit = f"槽位「{sid}」"
                break
        if not hit:
            for marker in pos.get("markers", []):
                if marker in text:
                    hit = f"标记「{marker}」"
                    break
        if hit:
            return {"type": ptype, "how": f"自动信号（{hit}）", "skipped": []}
    return {"type": default, "how": "缺省", "skipped": []}


# ==========================================================================
# lint 面
# ==========================================================================
def _element_missing(elem: dict, scope_text: str) -> bool:
    return not re.search(elem["pattern"], scope_text)


def _exempt_spans(text: str, pairs: list[list[str]]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for pair in pairs:
        if not pair or len(pair) != 2:
            continue
        open_ch, close_ch = pair[0], pair[1]
        start = 0
        while True:
            i = text.find(open_ch, start)
            if i < 0:
                break
            j = text.find(close_ch, i + len(open_ch))
            if j < 0:
                break
            spans.append((i, j + len(close_ch)))
            start = j + len(close_ch)
    return spans


def check_wordlist(ap: dict, text: str) -> list[dict]:
    """唠叨词表扫描：命中即报「改机制不靠措辞」。词表自陈（括号/引号里的列举）豁免。"""
    spans = _exempt_spans(text, ap.get("exempt_pairs", []))
    hits: list[dict] = []
    for word in ap.get("words", []):
        for m in re.finditer(re.escape(word), text):
            if any(s <= m.start() < e for s, e in spans):
                continue
            line = text[: m.start()].count("\n") + 1
            hits.append({"id": ap["id"], "kind": ap["kind"], "label": ap.get("label", ""),
                         "msg": f"第 {line} 行出现唠叨词「{word}」——改机制不靠措辞",
                         "where": f"line {line}"})
    return hits


def check_redblue_cross(ap: dict, text: str, root: Path) -> list[dict]:
    """红蓝书交叉引用：禁词表复用红蓝工具政策件（单一事实源）；不自认席位＝不适用。"""
    src = root / str(ap.get("forbidden_source", ""))
    try:
        doc = tomllib.loads(src.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [{"id": ap["id"], "kind": ap["kind"], "label": ap.get("label", ""),
                 "msg": f"禁词表读不了（{ap.get('forbidden_source')}）：{exc}", "where": "policy"}]
    node: object = doc
    for part in str(ap.get("forbidden_path", "")).split("."):
        node = node.get(part, {}) if isinstance(node, dict) else {}
    forbidden = node if isinstance(node, dict) else {}
    self_markers = ap.get("self_markers", {})
    out: list[dict] = []
    for seat, markers in forbidden.items():
        mine = self_markers.get(seat, [])
        if not any(m in text for m in mine):
            continue
        for marker in markers:
            if marker in text:
                out.append({"id": ap["id"], "kind": ap["kind"], "label": ap.get("label", ""),
                            "msg": f"{seat} 席书出现对方侧标记「{marker}」——零交叉引用（越界即拒）",
                            "where": marker})
    return out


def lint(policy: dict, text: str, override_type: str | None, root: Path = ROOT) -> dict:
    """核一份任务书：回 {type, how, slot_checks, violations, manual}。"""
    sections = split_sections(text)
    slots = policy.get("skeleton", {}).get("slots", [])
    slot_defs = {str(s.get("id", "")): s for s in slots}
    found = {sid: detect_slot(slot, text, sections) for sid, slot in slot_defs.items()}
    tinfo = resolve_type(policy, text, found, override_type)
    tname = tinfo["type"]
    sets = {str(s.get("type", "")): s for s in policy.get("types", {}).get("sets", [])}
    required_slots = list(sets.get(tname, {}).get("required", [])) if tname else []

    ap_by_slot: dict[str, dict] = {}
    ap_by_slot_elem: dict[tuple[str, str], dict] = {}
    for ap in policy.get("antipatterns", []):
        kind = ap.get("kind")
        if kind == "slot_missing":
            ap_by_slot[str(ap.get("slot", ""))] = ap
        elif kind == "slot_element":
            ap_by_slot_elem[(str(ap.get("slot", "")), str(ap.get("element", "")))] = ap

    violations: list[dict] = []
    slot_checks: list[dict] = []

    # —— 骨架槽位 ——
    for sid in required_slots:
        slot = slot_defs.get(sid)
        if slot is None:
            continue
        info = found[sid]
        covered = str(slot.get("covered_by", "") or "")
        if not info["present"]:
            if covered:
                continue        # 由反模式规则代报（不重复计红）
            violations.append({"id": f"missing_slot:{sid}", "kind": "slot",
                               "slot": sid, "label": slot.get("label", sid),
                               "msg": f"缺节「{slot.get('label', sid)}」", "where": sid})
            slot_checks.append({"id": sid, "label": slot.get("label", sid),
                                "ok": False, "detail": "缺节"})
            continue
        missing: list[str] = []
        for elem in slot.get("required", []):
            eid = str(elem.get("id", ""))
            if (sid, eid) in ap_by_slot_elem:
                continue        # 该要素由反模式规则代报
            if _element_missing(elem, info["scope"]):
                missing.append(elem.get("label", eid))
                violations.append({"id": f"slot_element:{sid}:{eid}", "kind": "element",
                                   "slot": sid, "element": eid,
                                   "label": slot.get("label", sid),
                                   "msg": f"「{slot.get('label', sid)}」缺必含要素：{elem.get('label', eid)}",
                                   "where": sid})
        slot_checks.append({"id": sid, "label": slot.get("label", sid), "ok": not missing,
                            "detail": "全要素在位" if not missing else "缺：" + "、".join(missing)})

    # —— 反模式 ——
    for ap in policy.get("antipatterns", []):
        kind = ap.get("kind")
        if kind == "wordlist":
            hits = check_wordlist(ap, text)
            violations.extend(hits)
            continue
        if kind == "slot_missing":
            sid = str(ap.get("slot", ""))
            info = found.get(sid, {"present": False})
            if not info["present"]:
                slot = slot_defs.get(sid, {})
                violations.append({"id": ap["id"], "kind": ap["kind"],
                                   "label": ap.get("label", ""),
                                   "msg": f"缺节「{slot.get('label', sid)}」——{ap.get('label', '')}",
                                   "where": sid})
            continue
        if kind == "slot_element":
            sid = str(ap.get("slot", ""))
            eid = str(ap.get("element", ""))
            info = found.get(sid, {"present": False})
            if not info["present"]:
                continue        # 缺节已单报
            elem = next((e for e in slot_defs.get(sid, {}).get("required", [])
                         if str(e.get("id")) == eid), None)
            if elem is None:
                continue
            if _element_missing(elem, info["scope"]):
                violations.append({"id": ap["id"], "kind": ap["kind"],
                                   "label": ap.get("label", ""),
                                   "msg": f"「{slot_defs[sid].get('label', sid)}」缺 {elem.get('label', eid)}",
                                   "where": sid})
            continue
        if kind == "redblue_cross":
            violations.extend(check_redblue_cross(ap, text, root))

    # —— 人判提示（manual_only：机器不判，交给主编排）——
    manual: list[dict] = []
    for item in policy.get("manual_only", []):
        trigger = str(item.get("trigger", "") or "")
        if not trigger:
            continue
        scope_slot = str(item.get("scope_slot", "") or "")
        if scope_slot:
            info = found.get(scope_slot, {"present": False})
            if not info["present"]:
                continue        # 作用域不在场＝本项无从判起（不提示）
            scope_text = info["scope"]
        else:
            scope_text = text
        if re.search(trigger, scope_text):
            manual.append({"id": item.get("id", ""), "label": item.get("label", ""),
                           "why": item.get("why", ""), "judge": item.get("judge", "")})

    skipped = [s for s in slot_defs if s not in required_slots]
    return {"type": tname, "how": tinfo["how"], "required_slots": required_slots,
            "skipped_slots": skipped, "slot_checks": slot_checks,
            "violations": violations, "manual": manual}


def cmd_lint(policy: dict, argv: list[str]) -> int:
    args = list(argv)
    override: str | None = None
    policy_path = POLICY
    target: str | None = None
    while args:
        arg = args.pop(0)
        if arg == "--type":
            override = args.pop(0) if args else ""
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        elif target is None:
            target = arg
        else:
            return emit("lint", "usage", "用法：lint <spec.md> [--type X] [--policy 件]", 2)
    if not target:
        return emit("lint", "usage", "用法：lint <spec.md> [--type X] [--policy 件]", 2)
    path = Path(target)
    if not path.is_file():
        return emit("lint", "usage", f"文件不在场：{target}", 2)
    text = path.read_text(encoding="utf-8")
    result = lint(policy, text, override)

    print(f"任务书 lint：{target}")
    print(f"分型：{result['type']}（{result['how']}）")
    if result["skipped_slots"]:
        print(f"（非本型必查节，未查：{'、'.join(result['skipped_slots'])}）")
    print("── 骨架槽位")
    for chk in result["slot_checks"]:
        mark = "✓" if chk["ok"] else "✗"
        print(f"  {mark} {chk['label']}——{chk['detail']}")
    print("── 反模式")
    ap_ids = [str(a.get("id")) for a in policy.get("antipatterns", [])]
    for apid in ap_ids:
        hits = [v for v in result["violations"] if v["id"] == apid]
        mark = "✓" if not hits else "✗"
        label = next((a.get("label", apid) for a in policy.get("antipatterns", [])
                      if str(a.get("id")) == apid), apid)
        detail = "无命中" if not hits else "；".join(h["msg"] for h in hits[:3])
        print(f"  {mark} {label}——{detail}")
    if result["manual"]:
        print("── 人判提示（machine 不判，归主编排人判）")
        for item in result["manual"]:
            print(f"  · {item['label']}——{item['why']}（判定人：{item['judge']}）")
    n = len(result["violations"])
    print(f"── 合计：{n} 条红（lint 只报告不拦截派工）")
    return emit("lint", "reject" if n else "ok",
                {"violations": result["violations"], "manual": result["manual"],
                 "type": result["type"], "how": result["how"],
                 "count": n}, 1 if n else 0,
                extra={"violations": result["violations"], "manual": result["manual"],
                       "type": result["type"], "how": result["how"], "count": n})


# ==========================================================================
# close 面（收口闸：机械核验不合并）
# ==========================================================================
def _run(cmd: list[str], cwd: Path, timeout: int = 1800) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "", f"超时（{timeout}s）"
    except OSError as exc:
        return 127, "", f"起不来：{exc}"
    return proc.returncode, proc.stdout, proc.stderr


def _git(args: list[str], cwd: Path) -> tuple[int, str]:
    code, out, err = _run(["git", *args], cwd, timeout=120)
    return code, (out if code == 0 else (out + err))


def _read_baseline(policy: dict, baseline_file: str | None, worktree: Path) -> tuple[list[str], str]:
    """基线红名单：从参数件读，或从门禁台账最近一行读（不硬编码）。"""
    if baseline_file:
        path = Path(baseline_file)
        if not path.is_file():
            return [], f"基线件不在场：{baseline_file}"
        raw = path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                data = data.get("failed", data.get("red", []))
            return [str(x) for x in data], "参数件"
        except json.JSONDecodeError:
            pass
        return [ln.strip() for ln in raw.splitlines() if ln.strip()], "参数件"
    ledger = worktree / str(policy.get("close", {}).get("ledger_path", ""))
    if not ledger.is_file():
        return [], "台账不在场"
    last = ""
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if line.strip():
            last = line
    if not last:
        return [], "台账空"
    try:
        row = json.loads(last)
    except json.JSONDecodeError as exc:
        return [], f"台账末行读不了：{exc}"
    gates = row.get("gates", {})
    reds = [name for name, val in gates.items() if val != "ok"]
    return reds, f"台账最近一行（commit={str(row.get('commit', ''))[:8]}）"


def _parse_gates_result(stdout: str) -> tuple[list[str] | None, str]:
    for line in reversed([ln.strip() for ln in stdout.splitlines() if ln.strip()]):
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        detail = data.get("detail", {})
        if isinstance(detail, dict) and "failed" in detail:
            return [str(x) for x in detail.get("failed", [])], "ok"
        return [], "ok"
    return None, "读不出门结果"


def check_commits(policy: dict, worktree: Path, base: str) -> dict:
    cfg = policy.get("close", {})
    code, out = _git(["log", "--oneline", f"{base}..HEAD"], worktree)
    if code != 0:
        return {"ok": False, "detail": f"git log {base}..HEAD 读不出来（基线分支不在场？）"}
    commits = [ln for ln in out.splitlines() if ln.strip()]
    if not commits:
        return {"ok": False, "detail": f"分支相对 {base} 没有提交（{base}..HEAD 空）"}
    code, out = _git(["diff", "--name-only", f"{base}...HEAD"], worktree)
    if code != 0:
        return {"ok": False, "detail": f"git diff {base}...HEAD 读不出来"}
    changed = [ln.strip() for ln in out.splitlines() if ln.strip()]
    hits = [p for p in changed
            for pat in cfg.get("exam_globs", [])
            if fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(p, pat.replace("/**", "/*"))]
    if not hits:
        return {"ok": False, "detail": f"diff 里没有考题件（找 {cfg.get('exam_globs')}）"}
    return {"ok": True, "detail": f"{len(commits)} 笔提交；考题件：{'、'.join(hits[:3])}",
            "commits": commits, "exam_files": hits}


def check_exam_run(policy: dict, worktree: Path, exam_files: list[str]) -> dict:
    cfg = policy.get("close", {})
    root = worktree / str(cfg.get("test_root", "runtime"))
    stems = []
    for f in exam_files:
        name = Path(f).name
        if name.startswith("test_") and name.endswith(".py"):
            stems.append(name[:-3])
    if not stems:
        return {"ok": False, "detail": "没有可跑的考题件名（test_*.py）"}
    outs = []
    for stem in stems:
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-k", stem]
        code, out, err = _run(cmd, root, timeout=1800)
        outs.append(f"{stem}:{'绿' if code == 0 else '红'}")
        if code != 0:
            tail = (out + err).strip().splitlines()[-3:]
            return {"ok": False, "detail": f"考题 {stem} 实跑红（{' | '.join(tail)[:400]}）",
                    "runs": outs}
    return {"ok": True, "detail": "考题实跑绿：" + "、".join(outs), "runs": outs}


def check_gates_twice(policy: dict, worktree: Path, baseline: list[str],
                      baseline_src: str, cmd: list[str] | None) -> dict:
    cfg = policy.get("close", {})
    runs = int(cfg.get("gates_runs", 2))
    cmd = cmd or list(cfg.get("cmd", []))
    if not cmd:
        return {"ok": False, "detail": "政策件没写 gates 命令"}
    reds_per_run: list[list[str]] = []
    for i in range(runs):
        code, out, err = _run(cmd, worktree, timeout=3600)
        reds, how = _parse_gates_result(out)
        if reds is None:
            return {"ok": False, "detail": f"第 {i + 1} 趟 gates 读不出结果（{how}）：{(out + err).strip()[-200:]}"}
        reds_per_run.append(reds)
    if len(reds_per_run) < 2:
        return {"ok": False, "detail": "gates 趟数不足两趟（对照不成立）"}
    second = reds_per_run[-1]
    new_reds = [r for r in second if r not in baseline]
    if new_reds:
        return {"ok": False,
                "detail": f"第二趟比基线多红：{'、'.join(new_reds)}（基线来源：{baseline_src}）",
                "second": second, "baseline": baseline}
    return {"ok": True,
            "detail": f"第二趟不劣于基线（红 {len(second)} 道：{'、'.join(second) or '无'}；基线来源：{baseline_src}）",
            "second": second, "baseline": baseline}


def check_supplement(policy: dict, worktree: Path, agents_cmd: list[str] | None,
                     handbook_cmd: list[str] | None) -> dict:
    """补笔检查：重渲后 AGENTS.md 与提交里那件逐字节同（不同＝补笔没做）＋handbook 对表。

    重渲会改盘上文件——渲完立刻复原（close 只报告不改文件），复原后再对 HEAD 判 diff。
    """
    cfg = policy.get("close", {})
    agents_cmd = agents_cmd or list(cfg.get("agents_cmd", []))
    handbook_cmd = handbook_cmd or list(cfg.get("handbook_cmd", []))
    if not agents_cmd or not handbook_cmd:
        return {"ok": False, "detail": "政策件没写重渲命令"}
    agents_path = worktree / "AGENTS.md"
    before = agents_path.read_bytes() if agents_path.is_file() else None
    code, out, err = _run(agents_cmd, worktree, timeout=600)
    if code != 0:
        if before is not None:
            agents_path.write_bytes(before)
        return {"ok": False, "detail": f"重渲命令失败：{(out + err).strip()[-300:]}"}
    code, diff_out = _git(["diff", "--exit-code", "--", "AGENTS.md"], worktree)
    if before is not None:
        agents_path.write_bytes(before)          # 复原：close 不许留改动
    elif agents_path.is_file():
        agents_path.unlink()
    if code != 0:
        return {"ok": False, "detail": "AGENTS.md 重渲后与提交里那件不同（补笔没做或做了没提交）"}
    code, out, err = _run(handbook_cmd, worktree, timeout=600)
    if code != 0:
        return {"ok": False, "detail": f"handbook --check 红：{(out + err).strip()[-300:]}"}
    return {"ok": True, "detail": "重渲 diff 空＋handbook --check 绿"}


def check_commit_prefix(policy: dict, worktree: Path) -> dict:
    cfg = policy.get("close", {})
    prefixes = [str(p) for p in cfg.get("commit_prefixes", [])]
    min_body = int(cfg.get("min_subject_body", 4))
    code, out = _git(["log", "-1", "--format=%s"], worktree)
    if code != 0:
        return {"ok": False, "detail": "git log 读不出末笔提交"}
    subject = out.strip()
    if not prefixes:
        return {"ok": False, "detail": "政策件没写 commit 前缀闭集"}
    hit = next((p for p in prefixes if subject.startswith(p)), None)
    if not hit:
        return {"ok": False, "detail": f"末笔提交信息不以规范前缀开头（要 {'/'.join(prefixes)}）：{subject[:80]}"}
    body = subject[len(hit):].lstrip("：: ")
    if len(body) < min_body:
        return {"ok": False, "detail": f"末笔提交信息只有前缀没有批号描述：{subject[:80]}"}
    return {"ok": True, "detail": f"前缀「{hit}」＋批号描述在位"}


def cmd_close(policy: dict, argv: list[str]) -> int:
    args = list(argv)
    worktree: str | None = None
    branch: str | None = None
    base: str | None = None
    baseline_file: str | None = None
    policy_path = POLICY
    gates_cmd: list[str] | None = None
    while args:
        arg = args.pop(0)
        if arg == "--worktree":
            worktree = args.pop(0) if args else ""
        elif arg == "--branch":
            branch = args.pop(0) if args else ""
        elif arg == "--base":
            base = args.pop(0) if args else ""
        elif arg == "--baseline":
            baseline_file = args.pop(0) if args else ""
        elif arg == "--gates-cmd":
            gates_cmd = args.pop(0).split() if args else []
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        else:
            return emit("close", "usage", f"不认的参数：{arg}", 2)

    wt = Path(worktree).resolve() if worktree else Path.cwd().resolve()
    if not (wt / ".git").exists():
        return emit("close", "usage", f"不是 git 工作树：{wt}", 2)
    if branch:
        code, out = _git(["rev-parse", "--verify", branch], wt)
        if code != 0:
            return emit("close", "usage", f"分支不在场：{branch}", 2)
    base = base or str(policy.get("close", {}).get("base_branch", "master"))
    baseline, baseline_src = _read_baseline(policy, baseline_file, wt)

    results: list[dict] = []
    exam_files: list[str] = []
    for chk in policy.get("close_checks", []):
        cid = str(chk.get("id", ""))
        kind = str(chk.get("kind", ""))
        if kind == "git_commits":
            res = check_commits(policy, wt, base)
            exam_files = res.get("exam_files", [])
        elif kind == "unittest_discover":
            res = check_exam_run(policy, wt, exam_files)
        elif kind == "gates_twice":
            res = check_gates_twice(policy, wt, baseline, baseline_src,
                                    gates_cmd or chk.get("cmd"))
        elif kind == "supplement_check":
            res = check_supplement(policy, wt, chk.get("agents_cmd"), chk.get("handbook_cmd"))
        elif kind == "commit_prefix":
            res = check_commit_prefix(policy, wt)
        else:
            res = {"ok": False, "detail": f"不识别的检查项 kind={kind}"}
        res.update({"id": cid, "label": chk.get("label", cid), "kind": kind,
                    "repro": chk.get("repro", "")})
        results.append(res)

    print(f"收口闸 close：{wt}（分支 {branch or '当前'}／基线 {base}）")
    print(f"基线红名单来源：{baseline_src}（{len(baseline)} 道红）")
    for res in results:
        mark = "✓" if res["ok"] else "✗"
        print(f"  {mark} {res['label']}——{res['detail']}")
        if not res["ok"] and res.get("repro"):
            print(f"      复现：{res['repro']}")
    n = sum(1 for r in results if not r["ok"])
    print(f"── 合计：{n}/{len(results)} 项红（close 只核验，不合并）")
    return emit("close", "reject" if n else "ok",
                {"checks": results, "failed": n, "baseline": baseline,
                 "baseline_source": baseline_src}, 1 if n else 0,
                extra={"checks": results, "failed": n, "baseline": baseline,
                       "baseline_source": baseline_src})


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.splitlines()[0])
        print("用法：taskbook lint <spec.md> | taskbook close [--worktree 路径]")
        return emit("usage", "无参显用法", 2)
    op = argv[0]
    rest = argv[1:]
    policy_path = POLICY
    for i, a in enumerate(rest):
        if a == "--policy" and i + 1 < len(rest):
            policy_path = Path(rest[i + 1])
    try:
        policy = load_policy(policy_path)
    except PolicyError as exc:
        print(f"政策件红（失败关闭，不猜）：{exc}")
        return emit(op, "reject", {"policy": str(exc)}, 2)
    if op == "lint":
        return cmd_lint(policy, rest)
    if op == "close":
        return cmd_close(policy, rest)
    print(f"不认的子命令：{op}")
    return emit("usage", f"不认的子命令 {op}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

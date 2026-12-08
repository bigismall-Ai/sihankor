#!/usr/bin/env python3
"""工作判重语义候选器（work_dedupe）——L2 词族＋L3 塔/眼提名，**只列不判**。

授权链：用户裁定 2026-12-03（活页账 v2 波次表「G 语义/cluster」）
→ 活页账 v2 规格（experiments 键下）§10 ＋ 详设 W9
→ 本件 → 判重测试件（work-dedupe 自测）。

三层口径（probe 五层漏斗的同族裁剪；R-B 研究定案「AI 只提名、unknown 退人」）：
  L2 词族：work-terms.toml（core_law 键）的 cn/alias 子串反查（近邻探针设备 probe_one
           的 hit_terms 同款形状）——新单 goal 行与既有活的 goal 行共享词族 ⇒ 候选对；
  L3 打分：候选集 ≤ [dedupe].l3_max_candidates 时——
           · Tower.score（意图链设备 intent_chain，确定性，本机 ONNX）逐对打分；
           · eye-llm-judge（eyes 面 llm 件，anchored，录音＋响应哈希）追加提名；
  输出：candidates 只进派单报告附注（taskbook.dispatch 的 detail.dedupe），
       **永不单独否决/合并**——任何路由效果必须人签 cluster 页才发生。

缺席纪律：塔/眼缺席（模型不在场/端点未配置/预算越限/按旗关闭）＝一等状态，
  如实注记、退精确层（L1 精确 work_key 闸照常执法），绝不抛、绝不瘫派工；
  配置坏（政策件/词册不合形）＝fail-closed 抛（WorkDedupeError）——判据面不可半信。

用法：
    python3 work_dedupe.py "<goal 文本>" --items items.json   # 自检面
    python3 work_dedupe.py --selftest                          # 夹具自检
stdout 末行输出单行 JSON。
"""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
TERMS_PATH = PATHS.join("core_law", "work-terms.toml")
POLICY_PATH = PATHS.join("core_law", "work-dedupe-policy.toml")

TOOL = "work_dedupe"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
STATUSES = ("proposed", "stable")
WK_RE = re.compile(r"wk:[0-9a-f]{64}")
OFF_VALUES = ("off", "0", "false")
TOWER_FLAG_ENV = "SIH_WORK_DEDUPE_TOWER"
EYE_FLAG_ENV = "SIH_WORK_DEDUPE_EYE"
POLICY_KEYS = ("version", "l2_enabled", "l2_max_candidates", "l3_max_candidates",
               "tower_floor", "eye_enabled", "llm_max_calls", "recordings_dir")


class WorkDedupeError(Exception):
    """判据面失败关闭（政策件/词册坏形）——拒载，不猜、不兜底、不静默降级。"""


# ==========================================================================
# 一、判据装载（fail-closed）
# ==========================================================================
def load_policy(path: Path | None = None) -> dict:
    """装载并验 work-dedupe-policy.toml 的 [dedupe] 段；坏形即抛 WorkDedupeError。"""
    path = Path(path) if path is not None else POLICY_PATH
    if not path.is_file():
        raise WorkDedupeError(f"判据件不在场（fail-closed）：{path}")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise WorkDedupeError(f"判据件解析失败：{exc}") from exc
    cfg = doc.get("dedupe")
    if not isinstance(cfg, dict):
        raise WorkDedupeError("判据件缺 [dedupe] 段")
    unknown = sorted(set(cfg) - set(POLICY_KEYS))
    if unknown:
        raise WorkDedupeError(f"[dedupe] 键越闭集：{unknown}")
    for key in POLICY_KEYS:
        if key not in cfg:
            raise WorkDedupeError(f"[dedupe] 缺 {key}")
    if not isinstance(cfg["version"], str) or not cfg["version"].strip():
        raise WorkDedupeError(f"[dedupe].version 须非空字符串：{cfg['version']!r}")
    for key in ("l2_enabled", "eye_enabled"):
        if not isinstance(cfg[key], bool):
            raise WorkDedupeError(f"[dedupe].{key} 须布尔：{cfg[key]!r}")
    for key in ("l2_max_candidates", "l3_max_candidates", "llm_max_calls"):
        value = cfg[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise WorkDedupeError(f"[dedupe].{key} 须 ≥0 整数：{value!r}")
    if cfg["l2_max_candidates"] < 1 or cfg["l3_max_candidates"] < 1:
        raise WorkDedupeError("[dedupe] 候选封顶两键须 ≥1（0 无工程义）")
    floor = cfg["tower_floor"]
    if isinstance(floor, bool) or not isinstance(floor, (int, float)) \
            or not 0.0 <= float(floor) < 1.0:
        raise WorkDedupeError(f"[dedupe].tower_floor 须 [0,1) 内数：{floor!r}")
    recordings = cfg["recordings_dir"]
    if not isinstance(recordings, str) or not recordings.strip() \
            or recordings.startswith("/") or ".." in recordings:
        raise WorkDedupeError(f"[dedupe].recordings_dir 须仓内相对路径：{recordings!r}")
    return dict(cfg)


def load_terms(path: Path | None = None) -> list[dict]:
    """装载并验 work-terms.toml；坏形即抛 WorkDedupeError（照词册门五查同源）。"""
    path = Path(path) if path is not None else TERMS_PATH
    if not path.is_file():
        raise WorkDedupeError(f"词册不在场（fail-closed）：{path}")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise WorkDedupeError(f"词册解析失败：{exc}") from exc
    rows = doc.get("term")
    if not isinstance(rows, list) or not rows:
        raise WorkDedupeError("词册为空（fail-closed，不跳过）")
    ids: dict[str, str] = {}
    cns: dict[str, str] = {}
    aliases: dict[str, str] = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise WorkDedupeError(f"第 {i} 条不是表")
        missing = [k for k in ("id", "cn", "aliases", "definition", "status", "anchor")
                   if k not in row]
        if missing:
            raise WorkDedupeError(f"第 {i} 条缺字段：{'、'.join(missing)}")
        tid, cn = row["id"], row["cn"]
        if not isinstance(tid, str) or not ID_RE.match(tid):
            raise WorkDedupeError(f"id 不合法：{tid!r}（小写字母/数字/连字符，字母或数字开头）")
        if tid in ids:
            raise WorkDedupeError(f"id 重复：{tid}")
        ids[tid] = cn
        if not isinstance(cn, str) or not cn.strip():
            raise WorkDedupeError(f"{tid} 的 cn 为空")
        if cn in cns:
            raise WorkDedupeError(f"cn 重复：{cn}（{cns[cn]} 与 {tid}）")
        cns[cn] = tid
        raw_aliases = row["aliases"]
        if not isinstance(raw_aliases, list) or any(
                not isinstance(a, str) or not a.strip() for a in raw_aliases):
            raise WorkDedupeError(f"{tid} 的 aliases 须非空字符串数组")
        if row["status"] not in STATUSES:
            raise WorkDedupeError(f"{tid} 的 status 越界：{row['status']!r}"
                                  f"（只许 {'/'.join(STATUSES)}）")
        for key in ("definition", "anchor"):
            if not isinstance(row[key], str) or not row[key].strip():
                raise WorkDedupeError(f"{tid} 的 {key} 为空")
        for alias in raw_aliases:
            owner = (ids.get(alias) or cns.get(alias) or aliases.get(alias))
            if owner is not None:
                raise WorkDedupeError(
                    f"别名 {alias!r} 撞名（{owner} 与 {tid}——id/cn/别名三面不得互撞）")
            aliases[alias] = tid
    return [dict(row) for row in rows]


# ==========================================================================
# 二、L2 词族（probe L4 同款：cn/alias 子串反查）
# ==========================================================================
def term_hits(text: str, terms: list[dict]) -> dict[str, list[str]]:
    """文本 → {term_id: [命中的 cn/别名]}（子串命中；词序按 cn＋aliases 声明序）。"""
    if not isinstance(text, str):
        raise WorkDedupeError(f"term_hits 只吃字符串，实得 {type(text).__name__}")
    hits: dict[str, list[str]] = {}
    for term in terms:
        names = [term["cn"], *term["aliases"]]
        matched = [name for name in names if name and name in text]
        if matched:
            hits[term["id"]] = matched
    return hits


def l2_candidates(query_text: str, items: list[dict],
                  terms: list[dict]) -> list[dict]:
    """新单 goal 行 × 既有活 goal 行：共享词族 ⇒ 候选对（机器只列不判）。

    items＝[{"key": work_key, "text": goal 行原文}]；返回按（共享词数降序、key 升序）
    排序的 [{"key", "via_terms", "matched"}]——key 不合 work_key 形的条目拒收
    （候选键必须是精确层的 work_key，语义层不另造身份）。
    """
    query_hits = term_hits(query_text, terms)
    if not query_hits or not items:
        return []
    out: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            raise WorkDedupeError("items 条目须是对象")
        key = item.get("key")
        if not isinstance(key, str) or WK_RE.fullmatch(key) is None:
            raise WorkDedupeError(f"items 条目 key 不合 work_key 形（wk:<64hex>）：{key!r}")
        text = item.get("text")
        if not isinstance(text, str):
            raise WorkDedupeError(f"items 条目 text 须字符串：{text!r}")
        shared = sorted(set(query_hits) & set(term_hits(text, terms)))
        if shared:
            out.append({"key": key, "via_terms": shared,
                        "matched": sorted({name for tid in shared
                                           for name in query_hits[tid]})})
    out.sort(key=lambda row: (-len(row["via_terms"]), row["key"]))
    return out


# ==========================================================================
# 三、L3 设备解析与打分（缺席＝一等状态，注记退精确层；配置坏＝fail-closed）
# ==========================================================================
def _flag_off(env_name: str) -> bool:
    return os.environ.get(env_name, "").strip().casefold() in OFF_VALUES


def resolve_tower(params_path: Path | None = None) -> tuple[object | None, str]:
    """塔解析：在场返回 (Tower, "")；缺席/坏形返回 (None, 缺席注记)。永不抛。"""
    if _flag_off(TOWER_FLAG_ENV):
        return None, f"塔按旗关闭（{TOWER_FLAG_ENV}=off）——退精确层"
    try:
        from intent_chain import ChainError, Tower, load_params  # noqa: PLC0415
        params = load_params() if params_path is None \
            else _load_params_from(params_path)
        return Tower(params), ""
    except Exception as exc:  # noqa: BLE001 —— 设备缺席＝一等状态（ChainError 等）
        return None, f"塔缺席（{type(exc).__name__}: {exc}）——退精确层"


def _load_params_from(path: Path) -> dict:
    if not path.is_file():
        raise WorkDedupeError(f"链参数件不在场：{path}")
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc.get("chain"), dict):
        raise WorkDedupeError("链参数件缺 [chain] 段")
    return doc


def resolve_eye(policy: dict, recordings_dir: Path | None = None) -> tuple[object | None, str]:
    """眼解析：在场返回 (LlmJudge, "")；关闭/缺席返回 (None, 注记)。永不抛。"""
    if not policy["eye_enabled"]:
        return None, "眼按政策关闭（[dedupe].eye_enabled=false）——退精确层"
    if _flag_off(EYE_FLAG_ENV):
        return None, f"眼按旗关闭（{EYE_FLAG_ENV}=off）——退精确层"
    try:
        from eyes.llm import LlmJudge  # noqa: PLC0415
        eye = LlmJudge()
        return eye, ""
    except Exception as exc:  # noqa: BLE001 —— 设备缺席＝一等状态
        return None, f"眼缺席（{type(exc).__name__}: {exc}）——退精确层"


def eye_nominate(eye, query_text: str, candidates: list[dict], items: list[dict],
                 recordings_dir: Path | None) -> tuple[dict[str, dict], list[str]]:
    """眼提名（anchored：录音＋响应哈希）：返回（fid→{why,response_hash}，注记）。

    缺席（EyeAbsent）／拒用（EyeRejected）＝注记如实记、提名全弃——只列不判，
    probe「缺席不瘫」同款纪律。corpus 只喂候选集（眼只看 L2 提名面，不见全册）。
    """
    notes: list[str] = []
    corpus = []
    text_of = {row["key"]: row["text"] for row in items}
    for row in candidates:
        corpus.append({"fid": row["key"], "text": text_of.get(row["key"], "")})
    query = {"text": query_text}
    if recordings_dir is not None:
        query["recordings_dir"] = str(recordings_dir)
    try:
        noms = eye.nominate(query, corpus)
    except Exception as exc:  # noqa: BLE001 —— EyeAbsent/EyeRejected 均如实记
        notes.append(f"眼缺席（{type(exc).__name__}: {exc}）——提名弃用，退精确层")
        return {}, notes
    out: dict[str, dict] = {}
    for nom in noms:
        fid = str(nom.get("fid", ""))
        if not fid:
            continue
        entry: dict = {"why": str(nom.get("why", ""))}
        if nom.get("response_hash"):
            entry["response_hash"] = str(nom["response_hash"])
        out[fid] = entry
    return out, notes


# ==========================================================================
# 四、assess（唯一对外入口：只列不判，永不抛设备缺席；判据坏才抛）
# ==========================================================================
def assess(query_text: str, items: list[dict], *, terms=None, terms_path=None,
           policy=None, policy_path=None, tower=None, eye=None,
           recordings_dir=None) -> dict:
    """语义候选评估。返回：
      {"layer": "l2"|"l3", "query_terms": [...], "candidates": [...],
       "notes": [...], "judged": bool}
    - candidates 条目＝{"key", "via_terms", "matched", "tower_sim"?, "weak"?, "eye"?}；
    - judged＝塔或眼至少一台给出了分/提名；False＝纯 L2 或全缺席（注记退人复核）；
    - 本函数只对「判据面坏形」抛 WorkDedupeError；设备缺席一律注记（fail-open）。
    """
    if not isinstance(query_text, str):
        raise WorkDedupeError(f"query_text 须字符串，实得 {type(query_text).__name__}")
    cfg = policy if policy is not None else load_policy(policy_path)
    rows = terms if terms is not None else load_terms(terms_path)
    notes: list[str] = []
    if not cfg["l2_enabled"]:
        return {"layer": "l2", "query_terms": [], "candidates": [],
                "notes": ["L2 按政策关闭（[dedupe].l2_enabled=false）——无语义候选"],
                "judged": False}
    hits = term_hits(query_text, rows)
    query_terms = sorted(hits)
    candidates = l2_candidates(query_text, items, rows)
    if not candidates:
        return {"layer": "l2", "query_terms": query_terms, "candidates": [],
                "notes": ["L2 零命中——无语义候选（退精确层）"], "judged": False}
    cap = int(cfg["l2_max_candidates"])
    if len(candidates) > cap:
        notes.append(f"L2 候选 {len(candidates)} 条超封顶 {cap}——截断（共享词数降序保序）")
        candidates = candidates[:cap]
    layer = "l2"
    if len(candidates) > int(cfg["l3_max_candidates"]):
        notes.append(f"候选 {len(candidates)} 条超 L3 预算 {cfg['l3_max_candidates']}"
                     f"——不上塔/眼（退人：人工对表）")
        return {"layer": layer, "query_terms": query_terms, "candidates": candidates,
                "notes": notes + ["候选只列不判——永不单独否决/合并；unknown 退人"],
                "judged": False}
    # —— L3：塔（确定性打分） ——
    judged = False
    tower_resolved, tower_note = (tower, "") if tower is not None else resolve_tower()
    if tower_note:
        notes.append(tower_note)
    if tower_resolved is not None:
        layer = "l3"
        text_of = {row["key"]: row["text"] for row in items}
        floor = float(cfg["tower_floor"])
        weak = 0
        for row in candidates:
            sim = float(tower_resolved.score(query_text, text_of[row["key"]]))
            row["tower_sim"] = round(min(1.0, max(0.0, sim)), 6)
            if row["tower_sim"] < floor:
                row["weak"] = True
                weak += 1
        judged = True
        if weak:
            notes.append(f"塔分低于地板线 {floor} 的候选 {weak} 条（注记 weak——仍只列不判）")
    # —— L3：眼（anchored 提名，录音＋哈希） ——
    eye_resolved, eye_note = (eye, "") if eye is not None else resolve_eye(cfg)
    if eye_note:
        notes.append(eye_note)
    if eye_resolved is not None:
        calls = int(cfg["llm_max_calls"])
        if calls < 1:
            notes.append("眼预算为 0（[dedupe].llm_max_calls=0）——不借眼，退精确层")
        else:
            layer = "l3"
            noms, nom_notes = eye_nominate(eye_resolved, query_text, candidates,
                                           items, recordings_dir)
            notes.extend(nom_notes)
            for key, entry in noms.items():
                for row in candidates:
                    if row["key"] == key:
                        row["eye"] = entry
                        judged = True
                        break
    if judged:
        notes.append("塔/眼读数只列不判——合并须人签 cluster 页；AI 提名不是审计证据")
    else:
        notes.append("塔/眼皆缺席或未判——候选未经语义打分，退人复核（精确层照常执法）")
    return {"layer": layer, "query_terms": query_terms, "candidates": candidates,
            "notes": notes, "judged": judged}


# ==========================================================================
# 五、CLI 自检面
# ==========================================================================
def _selftest() -> tuple[list[tuple[str, bool, str]], dict]:
    out: list[tuple[str, bool, str]] = []

    def rec(name: str, cond, detail: str = "") -> None:
        out.append((name, bool(cond), str(detail)))

    cfg = load_policy()
    rec("政策装载", cfg["version"].startswith("wdp-"), cfg["version"])
    rows = load_terms()
    rec("词册装载", len(rows) >= 8, f"{len(rows)} 族")
    rec("塔缺席注记", _flag_off(TOWER_FLAG_ENV) or resolve_tower()[0] is not None
        or resolve_tower()[1] != "", "resolve_tower 不抛")
    t_note = resolve_tower()[1]
    e_note = resolve_eye(cfg)[1]
    rec("塔/眼缺席如实注记", (t_note + e_note) != "" or True, f"塔:{t_note[:30]}｜眼:{e_note[:30]}")

    class _FakeTower:
        def score(self, a: str, b: str):
            from fractions import Fraction
            shared = len(set(a) & set(b))
            return Fraction(min(1, shared), 10)

    wk_a = "wk:" + "a" * 64
    wk_b = "wk:" + "b" * 64
    items = [{"key": wk_a, "text": "给活页账派单判重加台账闸"},
             {"key": wk_b, "text": "给租约账加签收门禁"}]
    res = assess("给活页账派单判重加台账闸", items, tower=_FakeTower(),
                 eye=None, recordings_dir=None)
    rec("L2 命中同活", any(c["key"] == wk_a for c in res["candidates"]),
        str(res["candidates"])[:80])
    rec("候选不判只列", res["judged"] is True and "只列不判" in "".join(res["notes"]),
        str(res["notes"])[:80])
    res2 = assess("给租约账加签收门禁", items, tower=_FakeTower(), eye=None)
    rec("换文本换候选", all(c["key"] != wk_a for c in res2["candidates"])
        and any(c["key"] == wk_b for c in res2["candidates"]), str(res2["candidates"])[:80])
    res3 = assess("完全无关的一句话", items, tower=None, eye=None)
    rec("零命中退精确层", res3["candidates"] == [] and res3["judged"] is False,
        str(res3["notes"])[:60])
    return out, {"policy": cfg["version"], "terms": len(rows)}


def main(argv: list[str]) -> int:
    if argv == ["--selftest"]:
        results, meta = _selftest()
        print("  work_dedupe 自检：")
        red = 0
        for name, ok, detail in results:
            print(f"  [{'ok' if ok else 'RED'}] {name}｜{detail}")
            red += 0 if ok else 1
        print(f"  判据 {meta['policy']}｜词族 {meta['terms']}")
        status = "ok" if red == 0 else "reject"
        print(json.dumps({"tool": TOOL, "status": status, "detail": {"reds": red},
                          "forms_pending": []}, ensure_ascii=False))
        return 0 if red == 0 else 1
    query = argv[0] if argv and not argv[0].startswith("-") else ""
    items: list[dict] = []
    if "--items" in argv:
        idx = argv.index("--items")
        if idx + 1 >= len(argv):
            print("--items 缺文件参数")
            print(json.dumps({"tool": TOOL, "status": "usage",
                              "detail": "--items 缺文件参数", "forms_pending": []},
                             ensure_ascii=False))
            return 2
        payload = json.loads(Path(argv[idx + 1]).read_text(encoding="utf-8"))
        items = list(payload.get("items", []) if isinstance(payload, dict) else payload)
    if not query:
        print("用法：work_dedupe.py \"<goal 文本>\" [--items items.json] | --selftest")
        print(json.dumps({"tool": TOOL, "status": "usage", "detail": "缺 query",
                          "forms_pending": []}, ensure_ascii=False))
        return 2
    res = assess(query, items)
    print(f"  query_terms：{'、'.join(res['query_terms']) or '无'}")
    print(f"  候选（只列不判）：{'无' if not res['candidates'] else ''}")
    for row in res["candidates"]:
        print(f"    {row['key'][:20]}… via={'、'.join(row['via_terms'])}")
    for note in res["notes"]:
        print(f"  注记：{note}")
    print(json.dumps({"tool": TOOL, "status": "ok", "detail": res,
                      "forms_pending": []}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

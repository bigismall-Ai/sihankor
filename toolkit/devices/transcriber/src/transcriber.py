#!/usr/bin/env python3
"""誊写员（transcriber）v1——口述文本机械誊成材料断言草稿，人点头落册，人签转正。

用法：
    python3 transcriber.py draft <口述文本> [--out <草稿.toml>]
    python3 transcriber.py --commit <草稿.toml>       # 人审改后收表落册（一律 pending）
    python3 transcriber.py --sign <M-xxx> --to <公式> --by <签名人>   # 人签转 derived＋留痕
    python3 transcriber.py --check                    # 自检：铭牌、事件链、账图对账、负例夹具
退出码：0＝ok；1＝拦；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

设备契约（铭牌 device-plates 册（core_law 键），RUL transcriber-v1）：
  · 纯机械，不接 LLM：按句切块（。！？；与换行）、编号预填（--commit 时按册内现况重派）、
    处置一律预填 pending、terms 对词册（terms.toml，core_law 键）机械切词——
    命中在册词记入 terms（按首现序），切不出的残留片段记入 unresolved（标待补，人审处置）；
    草稿逐条带格式 lint（一句一断言、词全在册）。
  · 人点头：草稿逐条 resolved = false 出厂，人审改后翻 true，--commit 只收 resolved 的条目
    （材料册规格 §四硬规矩之二：落地前人点头确认「这确实是我要说的」）。
  · 落册一律 pending（RT-11 设备面执法）：--commit 强制 disposition = "pending"，
    转 derived 只走 --sign（必带 --by 签名人），并向 material-events.ndjson（material_events 键）
    追加 logged 事件（RT-12 设备面执法：转移留痕可重放）。
  · 事件账 append-only、无时间戳、无随机：同一转移在相同账本头下重放，字节确定。
  · --check：铭牌在场且三格齐（NPL-01）＋事件链自洽（prev/hash、kind 闭集、签名人非空）
    ＋账图对账（重放事件对回 claims.toml 现态）＋负例夹具三型证闸可杀。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
MODEL = PATHS.get("core_mathematical_model")
LAW = PATHS.get("core_law")
CLAIMS = PATHS.join("core_mathematical_model", "_material", "claims.toml")
TERMS = PATHS.join("core_law", "terms.toml")
PLATES = PATHS.join("core_law", "device-plates.toml")
EVENTS = PATHS.path("material_events")
#: 誊写草稿目录（按键取：写入目标走 path()——旧写法「generated 键＋字面子路径」
#: 撞 path-map 第 269 行的搬迁，搬完还落旧地方；R96.1①）。
DRAFT_DIR = PATHS.path("state_transcribe_drafts")

TOOL = "transcriber"
GENESIS = "0" * 16
EVENT_KEYS = frozenset({"kind", "claim", "from", "to", "fact", "by", "prev", "hash"})
EVENT_KINDS = frozenset({"logged"})
SENT_SPLIT = re.compile(r"[。！？；\n]+")
# 残留切分的标点面（机械闭集）：中英文标点与空白，不猜词性。
PUNCT = "，、：（）{}[]（）—…·,.:;?!-_\t 　 "


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


# ==========================================================================
# 一、法源面装载
# ==========================================================================
def load_terms() -> list[str]:
    """词册可用名（cn＋别名），按长度降序——切词时长词优先，防短词吃掉长词。"""
    doc = tomllib.loads(TERMS.read_text(encoding="utf-8"))
    names = {t["cn"] for t in doc.get("term", [])}
    for t in doc.get("term", []):
        names.update(a for a in t.get("aliases", []) if isinstance(a, str))
    return sorted(names, key=lambda s: (-len(s), s))


def load_claims() -> list[dict]:
    return tomllib.loads(CLAIMS.read_text(encoding="utf-8")).get("claim", [])


def next_claim_id(claims: list[dict]) -> str:
    nums = [int(c["id"].split("-")[1]) for c in claims
            if c.get("id", "").startswith("M-")
            and c["id"].split("-")[1].isdigit()]
    return f"M-{max(nums, default=0) + 1:03d}"


def load_formula_ids() -> set[str]:
    sys.path.insert(0, str(PATHS.get("toolkit_devices")))
    import tide_poc as tp

    tp.reset_state()
    tp.load_axioms()
    recs = tp.load_records()
    try:
        tp.load_and_register(recs)
    except tp.LoadReject as e:
        raise ValueError(f"模型册拒载：{e}") from e
    return set(tp.REG)


# ==========================================================================
# 二、draft：按句切块＋机械切词（纯机械，不接 LLM）
# ==========================================================================
def split_sentences(text: str) -> list[str]:
    out = []
    for chunk in SENT_SPLIT.split(text):
        chunk = chunk.strip()
        if chunk:
            out.append(chunk)
    return out


def cut_terms(sentence: str, term_names: list[str]) -> tuple[list[str], list[str]]:
    """对词册切词：命中在册词按句中首现序记入 terms；切不出的残留片段记入 unresolved（待补）。

    机械两步：长词优先从句中划走命中的在册词（防短词吃长词）；剩余文本按标点再切，
    非空残留即「切不出的部分」。不猜词性、不猜语义——判断是人审的事。
    """
    rest = sentence
    hits: list[tuple[int, str]] = []
    for name in term_names:
        if name in rest:
            hits.append((sentence.find(name), name))
            rest = rest.replace(name, "|")
    for ch in PUNCT:
        rest = rest.replace(ch, "|")
    unresolved = [frag for frag in rest.split("|") if frag.strip()]
    return [name for _idx, name in sorted(hits)], unresolved


def lint_sentence(text: str) -> list[str]:
    """格式 lint：一句一断言（切不出第二句）、非空。"""
    problems = []
    if not text.strip():
        problems.append("空句")
    if len(split_sentences(text + "。")) > 1:
        problems.append("不是一句（断言一句一断言，禁复合句）")
    return problems


def build_draft_rows(text: str, claims: list[dict]) -> list[dict]:
    term_names = load_terms()
    nid = next_claim_id(claims)
    rows = []
    for i, sent in enumerate(split_sentences(text)):
        hits, unresolved = cut_terms(sent, term_names)
        rows.append({"id": f"{nid}+{i}", "text": sent, "terms": hits,
                     "unresolved": unresolved, "resolved": False,
                     "disposition": "pending",
                     "lint": lint_sentence(sent)})
    return rows


def render_draft(rows: list[dict], source: str) -> str:
    out = ["# 誊写员草稿（生成物，人审可改；逐条 resolved = true 才能收表）",
           f"# 口述源：{source}",
           "# 设备契约：铭牌 device-plates 册（core_law 键）（RUL transcriber-v1）；"
           "落册配方：material-schema.md（core_law 键）",
           "# unresolved＝机械切不出的部分（待补）：人审处置——删掉、或先入词册再切；"
           "id 为预填（--commit 时按册内现况重派）", ""]
    for r in rows:
        out.append("[[draft]]")
        out.append(f'id = "{_esc(r["id"])}"')
        out.append(f'text = "{_esc(r["text"])}"')
        out.append("terms = [" + ", ".join(f'"{_esc(t)}"' for t in r["terms"]) + "]")
        out.append("unresolved = [" + ", ".join(f'"{_esc(u)}"' for u in r["unresolved"]) + "]")
        out.append(f'resolved = {str(r["resolved"]).lower()}')
        out.append('disposition = "pending"')
        note = ("待补：" + "、".join(r["unresolved"])) if r["unresolved"] else ""
        if r["lint"]:
            note = (note + "｜" if note else "") + "lint：" + "、".join(r["lint"])
        out.append(f'note = "{_esc(note)}"')
        out.append("")
    return "\n".join(out) + "\n"


# ==========================================================================
# 三、--commit：人点头收表，落册一律 pending（RT-11 设备面执法）
# ==========================================================================
def commit_draft(path: Path) -> list[str]:
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    rows = doc.get("draft", [])
    if not rows:
        return ["草稿没有条目"], []
    problems = []
    term_names = set(load_terms())
    for r in rows:
        tag = r.get("id", "?")
        if not r.get("text", "").strip():
            problems.append(f"{tag} 空句")
        if not r.get("resolved", False):
            problems.append(f"{tag} 人审未点头（resolved = false 不收表）")
        if r.get("disposition") != "pending":
            problems.append(f"{tag} 落册一律 pending（RT-11：转 derived 只走 --sign）")
        for t in r.get("terms", []):
            if t not in term_names:
                problems.append(f"{tag} 词不在册：{t}（先入词册或从 terms 删掉）")
        problems += [f"{tag} {p}" for p in lint_sentence(r.get("text", ""))]
    if problems:
        return problems, []
    claims = load_claims()
    with open(CLAIMS, "a", encoding="utf-8") as f:
        for r in rows:
            cid = next_claim_id(claims)
            f.write(f'\n[[claim]]\nid = "{cid}"\ntext = "{_esc(r["text"])}"\n')
            f.write("terms = [" + ", ".join(f'"{_esc(t)}"' for t in r.get("terms", [])) + "]\n")
            f.write('disposition = "pending"\n')
            note = r.get("note", "")
            if note:
                f.write(f'note = "{_esc(note)}"\n')
            claims.append({"id": cid})
    return [], [r.get("text", "") for r in rows]


# ==========================================================================
# 四、--sign：人签转 derived＋留痕（RT-12 设备面执法）
# ==========================================================================
def load_events() -> list[dict]:
    if not EVENTS.exists():
        return []
    out = []
    for line in EVENTS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def _event_hash(payload: dict, prev: str) -> str:
    body = {k: v for k, v in payload.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + body["kind"] + "|" + _canon(body))


def append_event(payload: dict) -> dict:
    events = load_events()
    prev = events[-1]["hash"] if events else GENESIS
    ev = dict(payload)
    ev["prev"] = prev
    ev["hash"] = _event_hash(ev, prev)
    with open(EVENTS, "a", encoding="utf-8") as f:
        f.write(_canon(ev) + "\n")
    return ev


def sign_claim(claim_id: str, fact: str, by: str) -> tuple[list[str], dict]:
    problems = []
    if not by.strip():
        problems.append("缺签名人（--by；RT-11：人签不得代签、不得无名）")
    rows = load_claims()
    row = next((c for c in rows if c.get("id") == claim_id), None)
    if row is None:
        problems.append(f"断言 {claim_id} 不在册")
    elif row.get("disposition") != "pending":
        problems.append(f"{claim_id} 已不是待定（现处置 {row.get('disposition')!r}，"
                        "转移只收 pending→derived）")
    fids = load_formula_ids()
    if fact not in fids:
        problems.append(f"落点公式不在册：{fact}")
    if problems:
        return problems, {}

    text = CLAIMS.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    # 定位该断言块（从 [[claim]] 起到下一个 [[claim]]），块内改处置、补落点
    start = hit = None
    for i, ln in enumerate(lines):
        if ln.strip() == "[[claim]]":
            start = i
        if start is not None and ln.strip() == f'id = "{claim_id}"':
            hit = i
            break
    if start is None or hit is None:
        return [f"{claim_id} 块定位失败（claims.toml 没有这条断言）"], {}
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].strip() == "[[claim]]":
            end = j
            break
    block = lines[start:end]
    out = []
    for ln in block:
        s = ln.strip()
        if s.startswith("disposition ="):
            ln = 'disposition = "derived"\n'
        out.append(ln)
        if s.startswith("disposition ="):
            out.append(f'derived_to = ["{fact}"]\n')
    lines[start:end] = out
    CLAIMS.write_text("".join(lines), encoding="utf-8")
    ev = append_event({"kind": "logged", "claim": claim_id, "from": "pending",
                       "to": "derived", "fact": fact, "by": by.strip()})
    return [], ev


# ==========================================================================
# 五、--check：铭牌＋事件链＋账图对账＋负例夹具（纯函数，坏料只进拷贝）
# ==========================================================================
def plate_version() -> str:
    return "npl:" + sha16(PLATES.read_text(encoding="utf-8"))


def check_plate() -> list[str]:
    if not PLATES.is_file():
        return [f"缺铭牌件 {PLATES.relative_to(REPO_ANCHOR)}（第一台设备走铭牌登记门）"]
    doc = tomllib.loads(PLATES.read_text(encoding="utf-8"))
    row = next((p for p in doc.get("plate", []) if p.get("id") == TOOL), None)
    if row is None:
        return [f"铭牌件没有 {TOOL} 的铭牌"]
    missing = [k for k in ("sig", "spec", "prov") if not str(row.get(k, "")).strip()]
    if missing:
        return [f"{TOOL} 铭牌缺三格：{missing}（NPL-01：口、规格、出处）"]
    return []


def verify_events(events: list[dict]) -> list[str]:
    """事件链自洽：键闭集、kind 闭集、签名人非空、prev/hash 逐条对。纯函数。"""
    problems: list[str] = []
    prev = GENESIS
    for i, ev in enumerate(events):
        tag = f"#{i}"
        if set(ev) != EVENT_KEYS:
            problems.append(f"{tag} 事件字段不符闭集：{sorted(set(ev) ^ EVENT_KEYS)}")
            continue
        if ev["kind"] not in EVENT_KINDS:
            problems.append(f"{tag} 事件种类 {ev['kind']!r} 不在闭集 {sorted(EVENT_KINDS)}")
        if not str(ev.get("by", "")).strip():
            problems.append(f"{tag} 事件无签名人（RT-11：人签不得无名）")
        if ev.get("prev") != prev:
            problems.append(f"{tag} prev 链断（对不上前一事件哈希）")
        if ev.get("hash") != _event_hash(ev, ev.get("prev", "")):
            problems.append(f"{tag} hash 与重算不符（事件被改或伪造）")
        prev = ev["hash"]
    return problems


def reconcile_events(events: list[dict], claims: list[dict],
                     formula_ids: set[str]) -> list[str]:
    """账图对账：重放事件对回 claims.toml 现态（RT-12：留痕可重放）。纯函数。"""
    problems: list[str] = []
    by_claim = {c.get("id"): c for c in claims}
    state: dict[str, dict] = {}
    for i, ev in enumerate(events):
        cid = ev.get("claim")
        if cid not in by_claim:
            problems.append(f"#{i} 事件的断言 {cid} 不在册")
            continue
        if ev.get("from") != state.get(cid, "pending"):
            problems.append(f"#{i} {cid} 转移起点对不上（事件 {ev.get('from')!r}，"
                            f"重放态 {state.get(cid, 'pending')!r}）")
        state[cid] = ev.get("to")
    for cid, disp in sorted(state.items()):
        cur = by_claim[cid].get("disposition")
        if cur != disp:
            problems.append(f"{cid} 处置被改而无事件（账 {disp!r}，册 {cur!r}——"
                            "绕开誊写员换了血）")
        if disp == "derived":
            targets = by_claim[cid].get("derived_to", [])
            if not targets:
                problems.append(f"{cid} 经事件转 derived 却无落点")
            for t in targets:
                if t not in formula_ids:
                    problems.append(f"{cid} 落点不在册：{t}")
    return problems


def _selftest_fixtures(events: list[dict], claims: list[dict],
                       formula_ids: set[str]) -> list[tuple[str, bool, str]]:
    import copy

    out: list[tuple[str, bool, str]] = []

    def rec(name, ok, detail=""):
        out.append((name, bool(ok), str(detail)))

    # 坏料一：事件体被改一字（hash 重算不符）
    if events:
        bad = copy.deepcopy(events)
        bad[0]["by"] = " impostor"
        rec("闸可杀·事件体被改即红（hash 重算不符）",
            any("重算不符" in x for x in verify_events(bad)),
            "；".join(verify_events(bad)[:2]))
    else:  # 无真事件时造一条自足假事件证同一道闸
        ev = {"kind": "logged", "claim": "M-900", "from": "pending",
              "to": "derived", "fact": sorted(formula_ids)[0], "by": "fixture",
              "prev": GENESIS}
        ev["hash"] = _event_hash(ev, GENESIS)
        ev["by"] = "changed"
        rec("闸可杀·事件体被改即红（hash 重算不符）",
            any("重算不符" in x for x in verify_events([ev])),
            "；".join(verify_events([ev])[:2]))
    # 坏料二：事件无签名人（RT-11）
    ev = {"kind": "logged", "claim": "M-900", "from": "pending", "to": "derived",
          "fact": sorted(formula_ids)[0], "by": "", "prev": GENESIS}
    ev["hash"] = _event_hash(ev, GENESIS)
    rec("闸可杀·无签名人的事件即红",
        any("无签名人" in x for x in verify_events([ev])),
        "；".join(verify_events([ev])[:2]))
    # 坏料三：处置被改而无事件（账图对账）
    if events:
        forged_claims = copy.deepcopy(claims)
        cid = events[0]["claim"]
        row = next((c for c in forged_claims if c.get("id") == cid), None)
        if row is not None:
            row["disposition"] = "rejected"
            rec("闸可杀·处置被改而无事件即红（账图对账）",
                any(cid in x and "被改而无事件" in x
                    for x in reconcile_events(events, forged_claims, formula_ids)),
                "；".join(reconcile_events(events, forged_claims, formula_ids)[:2]))
    else:
        rec("闸可杀·处置被改而无事件即红（账图对账）", True, "无真事件，跳过（事件一落即接手）")
    return out


def cmd_check() -> int:
    results: list[tuple[str, bool, str]] = []
    plate = check_plate()
    results.append(("铭牌在场且三格齐（NPL-01：口、规格、出处）",
                    not plate, "；".join(plate)))
    events = load_events()
    chain = verify_events(events)
    results.append((f"事件链自洽（{EVENTS.relative_to(REPO_ANCHOR)}，{len(events)} 事件）",
                    not chain, "；".join(chain[:3])))
    fids = load_formula_ids()
    recon = reconcile_events(events, load_claims(), fids)
    results.append(("账图对账（重放事件＝claims 现态；RT-12）",
                    not recon, "；".join(recon[:3])))
    results += _selftest_fixtures(events, load_claims(), fids)
    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    print(f"\n  {passed}/{len(results)} 项通过")
    return emit("ok" if passed == len(results) else "reject",
                {"fixtures": {"pass": passed, "total": len(results)},
                 "events": len(events),
                 "plate_version": plate_version() if not plate else None},
                0 if passed == len(results) else 1)


# ==========================================================================
# 六、CLI
# ==========================================================================
def main(argv: list[str]) -> int:
    try:
        if not argv:
            return emit("usage", "transcriber.py draft <口述> [--out <草稿>] │ "
                                 "--commit <草稿> │ --sign <M-xxx> --to <公式> --by <人> │ --check", 2)
        if argv[0] == "draft":
            if len(argv) < 2:
                return emit("usage", "draft <口述文本> [--out <草稿.toml>]", 2)
            src = Path(argv[1])
            text = src.read_text(encoding="utf-8")
            claims = load_claims()
            rows = build_draft_rows(text, claims)
            out = Path(argv[3]) if len(argv) > 3 and argv[2] == "--out" else (
                DRAFT_DIR / f"{src.stem}.toml")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(render_draft(rows, str(src)), encoding="utf-8")
            for r in rows:
                mark = "待补" if r["unresolved"] else "全切"
                print(f"  草稿 {r['id']}｜{mark}｜terms={'、'.join(r['terms']) or '∅'}"
                      f"｜待补={'、'.join(r['unresolved']) or '∅'}｜{r['text']}")
            print(f"  已写 {out.relative_to(REPO_ANCHOR)}（人审改完逐条 resolved = true，"
                  "再跑 --commit）")
            return emit("ok", {"drafts": len(rows), "path": str(out.relative_to(REPO_ANCHOR)),
                               "unresolved": sum(len(r["unresolved"]) for r in rows)}, 0)
        if argv[0] == "--commit":
            if len(argv) != 2:
                return emit("usage", "--commit <草稿.toml>", 2)
            problems, done = commit_draft(Path(argv[1]))
            if problems:
                for p in problems:
                    print(f"  [RED] {p}")
                return emit("reject", {"problems": problems}, 1)
            print(f"  已落册 {len(done)} 条（一律 pending；转 derived 走 --sign）")
            return emit("ok", {"committed": len(done)}, 0)
        if argv[0] == "--sign":
            args = list(argv[1:])
            claim = fact = by = None
            i = 0
            while i < len(args):
                if args[i] == "--to":
                    fact = args[i + 1]
                    i += 2
                elif args[i] == "--by":
                    by = args[i + 1]
                    i += 2
                else:
                    claim = args[i]
                    i += 1
            if not claim or not fact or not by:
                return emit("usage", "--sign <M-xxx> --to <公式> --by <签名人>", 2)
            problems, ev = sign_claim(claim, fact, by)
            if problems:
                for p in problems:
                    print(f"  [RED] {p}")
                return emit("reject", {"problems": problems}, 1)
            print(f"  {claim} 人签转 derived（落点 {fact}，签名人 {by}）；"
                  f"logged 事件 {ev['hash']} 已入账")
            return emit("ok", {"claim": claim, "fact": fact, "event": ev["hash"],
                               "ledger": str(EVENTS.relative_to(REPO_ANCHOR))}, 0)
        if argv[0] == "--check":
            if len(argv) != 1:
                return emit("usage", "--check", 2)
            return cmd_check()
        return emit("usage", f"不认识的参数：{argv[0]}", 2)
    except (OSError, ValueError, KeyError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

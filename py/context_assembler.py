#!/usr/bin/env python3
"""上下文装配器（context-assembler）——按种类注册表把候选小节装成一轮上下文，超限转指针。

用法：
    python3 py/context_assembler.py <装配单> [--artifacts <物件库目录>] [--out <输出文件>]
    python3 py/context_assembler.py --check      # 自检：注册表失败关闭＋六型负例＋正例
    python3 py/context_assembler.py --registry <注册表> --check   # 夹具换册（自检用）
退出码：0＝装配成功／自检全绿；1＝拒装／自检红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）；装配结果先落 --out（缺省 stdout 之前打印）。

判据全部住数据件（core/law/context-kinds.toml），代码只求值、零私设规则：
  - CTX-15 小节必有已声明种类：未知 kind 即拒装（不猜、不落默认）；
  - CTX-16 单元预算与指针：单节 tokens 超该类 unit_budget_tokens 即转指针卡（原文留物件库，
    卡上只放 ref／size_tokens／preview，trust 与 version 继承）；指针 ref 不可解即拒装；
  - CTX-02／14 总额预算：按 budget_share 分份额，超份额按 drop 策略丢弃并逐条留痕（CTX-03）；
  - CTX-04 规范形：卡片按（种类序、id）固定排序，ctx_version＝规范形哈希，同入同出；
  - CTX-05 入选有据：search／lazy 类必须 match="hit"（未检索命中即拒装），filtered 类须带
    filtered_from 且可解；
  - CTX-06 摘要保引用：summary 类必须带 refs，且 refs 全部可解（引用原文，不许编）；
  - CTX-09 不可信：指针继承原 kind 的 trust；untrusted 的 verify 不得为 none（加载即验）；
  - CTX-12 陈旧传播：卡片带 version，上游版本一变即判旧（stale 面，含指针卡）；
  - CTX-07／13 交接：check_handoff 验子上下文 ⊆ 父上下文 ∪ 明借清单。
装配单格式见 py/context_assembler.py 头注与 --check 夹具；token 数由调用方给（本器不猜分词）。
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "core" / "law" / "context-kinds.toml"

TOOL = "context-assembler"
LOADINGS = frozenset({"resident", "lazy", "search", "filtered", "summary"})
TRUSTS = frozenset({"trusted", "trusted-schema", "untrusted"})
DROPS = frozenset({"never", "lowest", "summarize"})
VERIFIES = frozenset({"guide", "intent", "schema", "independent", "spec",
                      "symbols", "source", "summary-refs", "refs", "declared", "none"})
MODES = frozenset({"auto", "inline", "pointer"})
KIND_KEYS = frozenset({
    "id", "source", "loading", "trust", "budget_share", "drop", "verify",
    "unit_budget_tokens", "pointer_preview_tokens", "expand_tool", "note",
})
# 可选键（有则验，无则无上限）：count_cap＝该类一次装配最多几节（INT-01 条数预算的执法面）。
OPTIONAL_KIND_KEYS = frozenset({"count_cap"})
SHARE_EPS = 1e-9
POINTER_OVERHEAD = 8          # 指针卡自身字段的 token 估（固定、可复算）


class AssembleError(Exception):
    """拒装：装配单或注册表不合口径（fail-closed，不拿半个上下文冒充）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail, "forms_pending": []},
                     ensure_ascii=False))
    return code


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# ==========================================================================
# 一、注册表加载（失败关闭：一样不合口径即整册拒载）
# ==========================================================================
def load_registry(path: Path = REGISTRY) -> dict:
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise AssembleError(f"种类注册表不在场：{path}") from e
    except tomllib.TOMLDecodeError as e:
        raise AssembleError(f"种类注册表读不了：{e}") from e
    reg = doc.get("registry")
    if not isinstance(reg, dict):
        raise AssembleError("缺 [registry] 段")
    for f in ("schema", "ruling", "calibration"):
        if not (isinstance(reg.get(f), str) and reg[f].strip()):
            raise AssembleError(f"[registry] 缺 {f}（schema／ruling／calibration 必填）")
    rows = doc.get("kind")
    if not isinstance(rows, list) or not rows:
        raise AssembleError("注册表无任何 [[kind]]（fail-closed，不空跑）")
    kinds: dict[str, dict] = {}
    total = 0.0
    for i, row in enumerate(rows, start=1):
        tag = f"[[kind]] 第 {i} 条"
        if not isinstance(row, dict):
            raise AssembleError(f"{tag} 不是表")
        missing = KIND_KEYS - set(row)
        extra = set(row) - KIND_KEYS - OPTIONAL_KIND_KEYS
        if missing:
            raise AssembleError(f"{tag} 缺字段 {sorted(missing)}")
        if extra:
            raise AssembleError(f"{tag} 多字段 {sorted(extra)}（键闭集，防拼写走私）")
        kid = row["id"]
        if not (isinstance(kid, str) and kid.strip()):
            raise AssembleError(f"{tag} id 须非空字符串")
        if kid in kinds:
            raise AssembleError(f"kind id 重复：{kid}")
        if row["loading"] not in LOADINGS:
            raise AssembleError(f"kind {kid} 的 loading 不在闭集 {sorted(LOADINGS)}")
        if row["trust"] not in TRUSTS:
            raise AssembleError(f"kind {kid} 的 trust 不在闭集 {sorted(TRUSTS)}")
        if row["drop"] not in DROPS:
            raise AssembleError(f"kind {kid} 的 drop 不在闭集 {sorted(DROPS)}")
        if row["verify"] not in VERIFIES:
            raise AssembleError(f"kind {kid} 的 verify 不在闭集 {sorted(VERIFIES)}")
        share = row["budget_share"]
        if not (isinstance(share, (int, float)) and not isinstance(share, bool)
                and 0.0 < float(share) <= 1.0):
            raise AssembleError(f"kind {kid} 的 budget_share 须 (0,1] 内数")
        ub, pv = row["unit_budget_tokens"], row["pointer_preview_tokens"]
        if "count_cap" in row and not (isinstance(row["count_cap"], int)
                                       and not isinstance(row["count_cap"], bool)
                                       and row["count_cap"] >= 1):
            raise AssembleError(f"kind {kid} 的 count_cap 须 ≥1 整数（可选键，有则验）")
        if not (isinstance(ub, int) and ub >= 1):
            raise AssembleError(f"kind {kid} 的 unit_budget_tokens 须 ≥1 整数")
        if not (isinstance(pv, int) and pv >= 1):
            raise AssembleError(f"kind {kid} 的 pointer_preview_tokens 须 ≥1 整数")
        if ub <= pv:
            raise AssembleError(f"kind {kid} 的 unit_budget_tokens 须大于 pointer_preview_tokens"
                                f"（否则指针卡比原文还大）")
        if row["trust"] == "untrusted" and row["verify"] == "none":
            raise AssembleError(f"kind {kid} 标 untrusted 却 verify=none（不可信必须有人验）")
        if not (isinstance(row["expand_tool"], str) and row["expand_tool"].strip()):
            raise AssembleError(f"kind {kid} 的 expand_tool 须非空字符串")
        total += float(share)
        kinds[kid] = dict(row)
    if total > 1.0 + SHARE_EPS:
        raise AssembleError(f"budget_share 总和 {total:.4f} > 1（份额越界，拒载）")
    order = {kid: i for i, kid in enumerate(kinds)}
    return {"meta": dict(reg), "kinds": kinds, "order": order,
            "version": "ck:" + sha16(canon({"registry": reg, "kind": list(rows)}))}


# ==========================================================================
# 二、物件库：ref 可解面（原文不进上下文，只放卡）
# ==========================================================================
def parse_ref(ref) -> tuple[str, int | None, int | None]:
    """ref 两种形：artifact:<相对路径>｜file:<相对路径>#L<a>-L<b>。"""
    if not (isinstance(ref, str) and ref.strip()):
        raise AssembleError("指针缺 ref（超限转指针必须有回指）")
    head, _, rest = ref.partition(":")
    if head not in ("artifact", "file") or not rest.strip():
        raise AssembleError(f"ref 形不合（须 artifact:<路径> 或 file:<路径>#L<a>-L<b>）：{ref!r}")
    start = end = None
    if head == "file":
        path, sep, span = rest.partition("#")
        if not sep:
            raise AssembleError(f"file ref 缺行范围（#L<a>-L<b>）：{ref!r}")
        if not (span.startswith("L") and "-L" in span):
            raise AssembleError(f"file ref 行范围形不合：{ref!r}")
        a, _, b = span[1:].partition("-L")
        if not (a.isdigit() and b.isdigit()):
            raise AssembleError(f"file ref 行号须为整数：{ref!r}")
        start, end = int(a), int(b)
        if start < 1 or end < start:
            raise AssembleError(f"file ref 行范围不合法：{ref!r}")
        return path, start, end
    return rest, None, None


def read_ref(ref: str, artifacts: Path) -> str:
    """按 ref 取出原文（可解＝文件在库、行范围在界内）；取不到即拒装。"""
    path, start, end = parse_ref(ref)
    if Path(path).is_absolute() or ".." in Path(path).parts:
        raise AssembleError(f"ref 只许物件库内相对路径：{ref!r}")
    target = artifacts / path
    if not target.is_file():
        raise AssembleError(f"指针指空：{ref!r} 在物件库 {artifacts} 取不到原文")
    lines = target.read_text(encoding="utf-8").splitlines()
    if start is None:
        return "\n".join(lines)
    if end > len(lines):
        raise AssembleError(f"指针行范围越界：{ref!r}（文件仅 {len(lines)} 行）")
    return "\n".join(lines[start - 1:end])


def resolvable(ref: str, artifacts: Path) -> bool:
    try:
        read_ref(ref, artifacts)
        return True
    except AssembleError:
        return False


# ==========================================================================
# 三、装配：选料 → 单元预算（转指针）→ 份额装箱（丢弃留痕）→ 规范形哈希
# ==========================================================================
def _section_checks(sec: dict, reg: dict) -> dict:
    sid = sec.get("id")
    if not (isinstance(sid, str) and sid.strip()):
        raise AssembleError("小节缺 id")
    kind = sec.get("kind")
    if kind not in reg["kinds"]:
        raise AssembleError(f"小节 {sid} 的种类 {kind!r} 未在注册表声明（CTX-15）")
    tokens = sec.get("tokens")
    if not (isinstance(tokens, int) and tokens >= 0):
        raise AssembleError(f"小节 {sid} 缺 tokens（整数，调用方给）")
    mode = sec.get("mode", "auto")
    if mode not in MODES:
        raise AssembleError(f"小节 {sid} 的 mode {mode!r} 不在 {sorted(MODES)}")
    return {"id": sid, "kind": kind, "tokens": tokens, "mode": mode,
            "trust": sec.get("trust", reg["kinds"][kind]["trust"]),
            "version": str(sec.get("version", "")),
            "serves": sec.get("serves", ""), "query": sec.get("query", ""),
            "match": sec.get("match", ""), "refs": list(sec.get("refs", [])),
            "content": sec.get("content", ""), "source": sec.get("source", ""),
            "ref": sec.get("ref", ""), "preview": sec.get("preview", ""),
            "filtered_from": sec.get("filtered_from", "")}


def _admissible(card: dict, reg: dict, artifacts: Path) -> None:
    """CTX-05／06／09：装载面与依据面（不合即拒装，不静默跳过）。"""
    k = reg["kinds"][card["kind"]]
    loading = k["loading"]
    if loading in ("search", "lazy") and card["match"] != "hit":
        raise AssembleError(f"小节 {card['id']}（{card['kind']}／{loading}）未检索命中就装入"
                            f"（match={card['match']!r}；CTX-05）")
    if loading == "summary":
        if not card["refs"]:
            raise AssembleError(f"小节 {card['id']} 是摘要却无 refs（CTX-06：摘要只许引用原文）")
        for r in card["refs"]:
            if not resolvable(r, artifacts):
                raise AssembleError(f"小节 {card['id']} 的摘要引用 {r!r} 取不到原文（不许编引用）")
    if loading == "filtered":
        if not card["filtered_from"]:
            raise AssembleError(f"小节 {card['id']} 是过滤结果却无 filtered_from（CTX-16：原文留库）")
        if not resolvable(card["filtered_from"], artifacts):
            raise AssembleError(f"小节 {card['id']} 的 filtered_from {card['filtered_from']!r} 指空")
    if card["trust"] == "untrusted" and k["verify"] == "none":
        raise AssembleError(f"小节 {card['id']} 标不可信而该 kind 无复核方式（CTX-09）")


def _make_card(card: dict, reg: dict, artifacts: Path) -> dict:
    k = reg["kinds"][card["kind"]]
    unit = int(k["unit_budget_tokens"])
    over = card["tokens"] > unit
    if card["mode"] == "inline" and over:
        raise AssembleError(f"小节 {card['id']} 超单元预算（{card['tokens']} > {unit}）却要求强内联"
                            f"（CTX-16：超限必须转指针）")
    if over or card["mode"] == "pointer":
        ref = card["ref"]
        if not ref:
            raise AssembleError(f"小节 {card['id']} 超单元预算（{card['tokens']} > {unit}）却无 ref"
                                f"（指针指空；CTX-16）")
        original = read_ref(ref, artifacts)
        preview = card["preview"]
        if not preview:
            limit = int(k["pointer_preview_tokens"]) * 4      # 粗估：一 token 约四字符
            preview = original[:limit]
        preview = preview.strip()
        if len(preview) > int(k["pointer_preview_tokens"]) * 4:
            raise AssembleError(f"小节 {card['id']} 的预览超过 pointer_preview_tokens")
        ptr = {"id": card["id"], "kind": card["kind"], "mode": "pointer",
               "ref": ref, "size_tokens": card["tokens"],
               "preview_tokens": int(math.ceil(len(preview) / 4)),
               "preview": preview, "trust": card["trust"], "version": card["version"],
               "serves": card["serves"], "expand_tool": k["expand_tool"]}
        ptr["tokens"] = ptr["preview_tokens"] + POINTER_OVERHEAD
        return ptr
    out = {"id": card["id"], "kind": card["kind"], "mode": "inline",
           "source": card["source"], "content": card["content"],
           "tokens": card["tokens"], "trust": card["trust"], "version": card["version"],
           "serves": card["serves"]}
    return out


def assemble(plan: dict, reg: dict, artifacts: Path) -> dict:
    task = plan.get("task")
    if not isinstance(task, dict):
        raise AssembleError("装配单缺 [task] 段")
    budget = task.get("budget")
    if not (isinstance(budget, int) and budget > 0):
        raise AssembleError("[task] budget 须正整数（这轮上下文预算）")
    raw = plan.get("section")
    if not isinstance(raw, list) or not raw:
        raise AssembleError("装配单无任何 [[section]]（空上下文不是装配结果）")

    cards: list[dict] = []
    for sec in raw:
        card = _section_checks(sec, reg)
        _admissible(card, reg, artifacts)
        cards.append(_make_card(card, reg, artifacts))

    # 份额装箱：按（种类序、id）固定排序；超份额按 drop 策略丢，逐条留痕（CTX-03）
    cards.sort(key=lambda c: (reg["order"].get(c["kind"], 999), c["id"]))
    dropped: list[dict] = []
    kept: list[dict] = []
    for card in cards:
        k = reg["kinds"][card["kind"]]
        cap = int(math.floor(budget * float(k["budget_share"])))
        same = [c for c in kept if c["kind"] == card["kind"]]
        count_cap = k.get("count_cap")
        if count_cap is not None and len(same) >= int(count_cap):
            if k["drop"] == "never":
                raise AssembleError(f"小节 {card['id']}（{card['kind']}）超条数上限"
                                    f"（{len(same)} 已达 count_cap={count_cap}）且该类不可丢")
            dropped.append({"id": card["id"], "kind": card["kind"],
                            "tokens": card["tokens"], "why": "over-count",
                            "policy": k["drop"]})
            continue
        used = sum(c["tokens"] for c in same)
        total_used = sum(c["tokens"] for c in kept)
        if used + card["tokens"] > cap or total_used + card["tokens"] > budget:
            if k["drop"] == "never":
                raise AssembleError(f"小节 {card['id']}（{card['kind']}）超份额且该类不可丢"
                                    f"（cap={cap}，已用={used}）")
            why = "over-share" if used + card["tokens"] > cap else "over-total"
            dropped.append({"id": card["id"], "kind": card["kind"],
                            "tokens": card["tokens"], "why": why,
                            "policy": k["drop"]})
            continue
        kept.append(card)
    if not kept:
        raise AssembleError("装配后零小节（预算或份额把所有料都挤掉了——先调预算/份额）")

    used_total = sum(c["tokens"] for c in kept)
    version = "ctx:" + sha16(canon(kept))
    by_kind: dict[str, int] = {}
    for c in kept:
        by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + c["tokens"]
    return {"ctx_version": version, "budget": budget, "used_tokens": used_total,
            "sections": kept, "dropped": dropped, "by_kind": by_kind,
            "kinds_version": reg["version"],
            "calibration": reg["meta"]["calibration"]}


# ==========================================================================
# 四、陈旧与交接（CTX-12／CTX-07／13）
# ==========================================================================
def stale(cards: list[dict], current_versions: dict[str, str]) -> list[str]:
    """上游任一节版本变了即判旧（指针卡同样带 version，别让它成死快照）。"""
    out = []
    for c in cards:
        now = current_versions.get(c["id"])
        if now is not None and now != c.get("version", ""):
            out.append(c["id"])
    return sorted(out)


def check_handoff(parent: list[dict], child: list[dict], shared: list[str]) -> None:
    """CTX-07／13：子上下文 ⊆ 父上下文 ∪ 明借清单；明借必须显式列出（暗借即拒）。"""
    allowed = {c["id"] for c in parent} | set(shared)
    extra = sorted({c["id"] for c in child} - allowed)
    if extra:
        raise AssembleError(f"交接越权：子上下文多出 {'、'.join(extra)}"
                            f"（不在父上下文也不在明借清单）")


# ==========================================================================
# 五、自检：注册表失败关闭＋六型负例＋正例（坏料一律内存夹具，不碰盘上注册表）
# ==========================================================================
def _fixture_registry() -> dict:
    return {
        "registry": {"schema": "context-kinds@1", "ruling": "context-assembler",
                     "calibration": "uncalibrated-v1"},
        "kind": [
            {"id": "charter", "source": "条", "loading": "resident", "trust": "trusted",
             "budget_share": 0.2, "drop": "never", "verify": "guide",
             "unit_budget_tokens": 100, "pointer_preview_tokens": 20,
             "expand_tool": "expand", "note": "夹具"},
            {"id": "snippet", "source": "文件", "loading": "search", "trust": "trusted",
             "budget_share": 0.4, "drop": "lowest", "verify": "source",
             "unit_budget_tokens": 50, "pointer_preview_tokens": 10,
             "expand_tool": "read_file_range", "note": "夹具"},
            {"id": "history", "source": "账本", "loading": "summary", "trust": "trusted",
             "budget_share": 0.1, "drop": "summarize", "verify": "summary-refs",
             "unit_budget_tokens": 60, "pointer_preview_tokens": 10,
             "expand_tool": "expand", "note": "夹具"},
            {"id": "tool-result", "source": "设备", "loading": "filtered",
             "trust": "untrusted", "budget_share": 0.3, "drop": "summarize",
             "verify": "independent", "unit_budget_tokens": 60,
             "pointer_preview_tokens": 10, "expand_tool": "expand", "note": "夹具"},
        ],
    }


def _write_registry(doc: dict, td: Path) -> Path:
    out = ["[registry]"]
    for k, v in doc["registry"].items():
        out.append(f'{k} = "{v}"')
    for row in doc["kind"]:
        out.append("")
        out.append("[[kind]]")
        for k, v in row.items():
            if isinstance(v, bool):
                out.append(f"{k} = {str(v).lower()}")
            elif isinstance(v, (int, float)):
                out.append(f"{k} = {v}")
            else:
                out.append(f'{k} = "{v}"')
    path = td / "context-kinds.toml"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def _fixture_plan(budget: int = 100, extra: list[dict] | None = None) -> dict:
    plan = {"task": {"budget": budget, "agent": "fixture"},
            "section": [
                {"id": "charter", "kind": "charter", "tokens": 15, "source": "章程",
                 "content": "你是夹具写手。"},
                {"id": "a.py#1-4", "kind": "snippet", "tokens": 20, "match": "hit",
                 "query": "add", "source": "a.py:1-4", "content": "def add(a,b):\n  return a+b",
                 "version": "v1"},
            ]}
    if extra:
        plan["section"] = plan["section"] + extra
    return plan


def selftest() -> list[tuple[str, bool, str]]:
    import tempfile

    out: list[tuple[str, bool, str]] = []

    def rec(name, ok, detail=""):
        out.append((name, bool(ok), str(detail)))

    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        art = td / "artifacts"
        art.mkdir()
        (art / "big.txt").write_text("\n".join(f"line {i}" for i in range(1, 41)),
                                     encoding="utf-8")
        (art / "a.py").write_text("def add(a,b):\n  return a+b\n", encoding="utf-8")

        good = load_registry(_write_registry(_fixture_registry(), td))
        rec("注册表正例·四 kinds 合规加载（指纹随全文）",
            len(good["kinds"]) == len(_fixture_registry()["kind"])
            and good["version"].startswith("ck:"), good["version"])

        # —— 注册表失败关闭（四型坏料）——
        bad = _fixture_registry()
        bad["kind"][0].pop("unit_budget_tokens")
        try:
            load_registry(_write_registry(bad, td))
            rec("注册表可杀·kind 缺字段即拒载", False, "没抓住")
        except AssembleError as e:
            rec("注册表可杀·kind 缺字段即拒载", "缺字段" in str(e), str(e))

        bad = _fixture_registry()
        bad["kind"][0]["budget_share"] = 0.6
        try:
            load_registry(_write_registry(bad, td))
            rec("注册表可杀·份额总和 > 1 即拒载", False, "没抓住")
        except AssembleError as e:
            rec("注册表可杀·份额总和 > 1 即拒载", "总和" in str(e), str(e))

        bad = _fixture_registry()
        bad["kind"][1]["unit_budget_tokens"] = 5
        bad["kind"][1]["pointer_preview_tokens"] = 10
        try:
            load_registry(_write_registry(bad, td))
            rec("注册表可杀·单元预算不大于预览即拒载", False, "没抓住")
        except AssembleError as e:
            rec("注册表可杀·单元预算不大于预览即拒载", "大于" in str(e), str(e))

        bad = _fixture_registry()
        next(r for r in bad["kind"] if r["id"] == "tool-result")["verify"] = "none"
        try:
            load_registry(_write_registry(bad, td))
            rec("注册表可杀·untrusted 却 verify=none 即拒载", False, "没抓住")
        except AssembleError as e:
            rec("注册表可杀·untrusted 却 verify=none 即拒载", "untru" in str(e).lower(), str(e))

        bad = _fixture_registry()
        bad["kind"][1]["count_cap"] = 0
        try:
            load_registry(_write_registry(bad, td))
            rec("注册表可杀·count_cap 非正整数即拒载", False, "没抓住")
        except AssembleError as e:
            rec("注册表可杀·count_cap 非正整数即拒载", "count_cap" in str(e), str(e))

        # —— 装配正例：确定性、份额、丢弃留痕 ——
        plan = _fixture_plan()
        got1 = assemble(plan, good, art)
        got2 = assemble(copy.deepcopy(plan), good, art)
        rec("装配正例·同入同出（两跑 ctx_version 与字节同）",
            canon(got1) == canon(got2) and got1["ctx_version"].startswith("ctx:"),
            got1["ctx_version"])
        rec("装配正例·规范序（charter 先于 snippet，按种类序）",
            [c["kind"] for c in got1["sections"]] == ["charter", "snippet"],
            str([c["kind"] for c in got1["sections"]]))

        # —— 条数上限（INT-01 执法面）：同类超过 count_cap 即按 drop 策略丢并留痕 ——
        reg_cap = copy.deepcopy(good)
        reg_cap["kinds"]["snippet"]["count_cap"] = 1
        res_cap = assemble(_fixture_plan(extra=[{"id": "b.py#1-2", "kind": "snippet",
                                                 "tokens": 10, "match": "hit",
                                                 "source": "b.py:1-2", "content": "y",
                                                 "version": "v1"}]), reg_cap, art)
        rec("条数上限·同类超 count_cap 即丢并留痕（why=over-count）",
            any(d["id"] == "b.py#1-2" and d["why"] == "over-count"
                for d in res_cap["dropped"]),
            canon(res_cap["dropped"]))
        reg_cap["kinds"]["snippet"]["drop"] = "never"
        try:
            assemble(_fixture_plan(extra=[{"id": "c.py#1", "kind": "snippet", "tokens": 10,
                                           "match": "hit", "source": "c.py:1",
                                           "content": "z", "version": "v1"}]), reg_cap, art)
            rec("条数上限·不可丢类超限即拒装", False, "没抓住")
        except AssembleError as e:
            rec("条数上限·不可丢类超限即拒装", "超条数上限" in str(e), str(e))

        # —— 六型负例 ——
        plan = _fixture_plan(extra=[{"id": "mystery", "kind": "unknown-kind",
                                     "tokens": 5, "match": "hit"}])
        try:
            assemble(plan, good, art)
            rec("负例一·未声明 kind 即拒装", False, "没抓住")
        except AssembleError as e:
            rec("负例一·未声明 kind 即拒装（CTX-15）", "未在注册表声明" in str(e), str(e))

        plan = _fixture_plan(extra=[{"id": "unsearched", "kind": "snippet",
                                     "tokens": 5, "match": "miss"}])
        try:
            assemble(plan, good, art)
            rec("负例二·按需小节未检索命中即拒装", False, "没抓住")
        except AssembleError as e:
            rec("负例二·按需小节未检索命中即拒装（CTX-05）", "未检索命中" in str(e), str(e))

        plan = _fixture_plan(extra=[{"id": "a.py#1-40", "kind": "snippet", "tokens": 80,
                                     "match": "hit", "mode": "inline",
                                     "source": "a.py:1-40", "content": "x", "version": "v1"}])
        try:
            assemble(plan, good, art)
            rec("负例三·超单元预算却强内联即拒装", False, "没抓住")
        except AssembleError as e:
            rec("负例三·超单元预算却强内联即拒装（CTX-16）", "强内联" in str(e), str(e))

        plan = _fixture_plan(extra=[{"id": "big", "kind": "snippet", "tokens": 80,
                                     "match": "hit", "source": "big.txt", "version": "v1"}])
        try:
            assemble(plan, good, art)
            rec("负例四·超限无 ref（指针指空）即拒装", False, "没抓住")
        except AssembleError as e:
            rec("负例四·超限无 ref（指针指空）即拒装（CTX-16）", "无 ref" in str(e), str(e))

        plan = _fixture_plan(extra=[{"id": "big2", "kind": "snippet", "tokens": 80,
                                     "match": "hit", "ref": "artifact:missing.txt",
                                     "version": "v1"}])
        try:
            assemble(plan, good, art)
            rec("负例五·指针 ref 取不到原文即拒装", False, "没抓住")
        except AssembleError as e:
            rec("负例五·指针 ref 取不到原文即拒装（指空）", "指空" in str(e), str(e))

        plan = _fixture_plan(extra=[{"id": "big3", "kind": "snippet", "tokens": 80,
                                     "match": "hit", "ref": "artifact:big.txt",
                                     "version": "v1"}])
        res = assemble(plan, good, art)
        ptr = [c for c in res["sections"] if c["id"] == "big3"]
        rec("负例六·超限转指针（原文留库、卡带 ref／size／preview／version）",
            len(ptr) == 1 and ptr[0]["mode"] == "pointer"
            and ptr[0]["ref"] == "artifact:big.txt" and ptr[0]["size_tokens"] == 80
            and ptr[0]["preview"] and ptr[0]["version"] == "v1"
            and ptr[0]["tokens"] <= good["kinds"]["snippet"]["unit_budget_tokens"],
            canon(ptr)[:160])
        rec("负例六·指针上游变即判旧（CTX-12，杀快照）",
            stale(ptr, {"big3": "v2"}) == ["big3"] and stale(ptr, {"big3": "v1"}) == [],
            f"stale(v2)={stale(ptr, {'big3': 'v2'})}")

        # —— 份额丢弃留痕：snippet 份额 0.5×100＝50，第二块 snippet 被挤掉 ——
        plan = _fixture_plan(extra=[{"id": "c.py#1-2", "kind": "snippet", "tokens": 40,
                                     "match": "hit", "source": "c.py:1-2",
                                     "content": "x", "version": "v1"}])
        res = assemble(plan, good, art)
        rec("份额正例·超份额按 drop 策略丢弃并逐条留痕（CTX-03）",
            any(d["id"] == "c.py#1-2" and d["why"] == "over-share" for d in res["dropped"]),
            canon(res["dropped"]))

        # —— 摘要引用、过滤原文、交接越权 ——
        plan = _fixture_plan(extra=[{"id": "sum1", "kind": "history", "tokens": 10,
                                     "refs": ["artifact:missing.txt"]}])
        try:
            assemble(plan, good, art)
            rec("负例·摘要引用取不到原文即拒装", False, "没抓住")
        except AssembleError as e:
            rec("负例·摘要引用取不到原文即拒装（CTX-06）", "取不到原文" in str(e), str(e))

        parent = [{"id": "a"}, {"id": "b"}]
        try:
            check_handoff(parent, [{"id": "a"}, {"id": "s"}], ["b"])
            rec("负例·交接越权即拒（CTX-07）", False, "没抓住")
        except AssembleError as e:
            rec("负例·交接越权即拒（CTX-07）", "交接越权" in str(e), str(e))
        try:
            check_handoff(parent, [{"id": "a"}, {"id": "b"}], [])
            rec("正例·交接子集不拒（CTX-07）", True)
        except AssembleError as e:
            rec("正例·交接子集不拒（CTX-07）", False, str(e))

    return out


def main(argv: list[str]) -> int:
    args = list(argv)
    registry = REGISTRY
    artifacts = ROOT / "generated" / "context-artifacts"
    out_path: Path | None = None
    if "--registry" in args:
        i = args.index("--registry")
        if i + 1 >= len(args):
            return emit("usage", "--registry 缺路径", 2)
        registry = Path(args[i + 1])
        del args[i:i + 2]
    if "--artifacts" in args:
        i = args.index("--artifacts")
        if i + 1 >= len(args):
            return emit("usage", "--artifacts 缺路径", 2)
        artifacts = Path(args[i + 1])
        del args[i:i + 2]
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            return emit("usage", "--out 缺路径", 2)
        out_path = Path(args[i + 1])
        del args[i:i + 2]

    if "--check" in args:
        try:
            reg = load_registry(registry)
        except AssembleError as e:
            print(f"  [FAIL] 注册表拒载：{e}")
            return emit("reject", f"注册表拒载：{e}", 1)
        print(f"  注册表：{registry.relative_to(ROOT) if registry.is_relative_to(ROOT) else registry}"
              f"｜{len(reg['kinds'])} kinds｜{reg['version']}｜{reg['meta']['calibration']}")
        results = selftest()
        bad = [r for r in results if not r[1]]
        for name, ok, detail in results:
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"   ← {detail}" if not ok else ""))
        print(f"  {len(results) - len(bad)}/{len(results)} 项通过｜装配器自检")
        return emit("ok" if not bad else "reject",
                    {"pass": len(results) - len(bad), "total": len(results),
                     "registry": reg["version"], "kinds": len(reg["kinds"]),
                     "failed": [r[0] for r in bad]}, 0 if not bad else 1)

    if not args:
        return emit("usage", "context_assembler.py <装配单> [--artifacts DIR] [--out FILE]｜--check", 2)
    if any(a.startswith("--") for a in args):
        return emit("usage", f"不认识的参数 {[a for a in args if a.startswith('--')]}", 2)
    plan_path = Path(args[0])
    try:
        reg = load_registry(registry)
        plan = tomllib.loads(plan_path.read_text(encoding="utf-8"))
        res = assemble(plan, reg, artifacts)
    except FileNotFoundError as e:
        return emit("usage", f"文件不在场：{e.filename}", 2)
    except (AssembleError, tomllib.TOMLDecodeError) as e:
        print(f"  [REJECT] {e}")
        return emit("reject", str(e), 1)
    body = json.dumps(res, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(body, encoding="utf-8")
        print(f"  已装 {len(res['sections'])} 节／丢 {len(res['dropped'])} 节｜{res['ctx_version']}")
    else:
        print(body, end="")
    return emit("ok", {"ctx_version": res["ctx_version"], "sections": len(res["sections"]),
                       "dropped": len(res["dropped"]), "used_tokens": res["used_tokens"],
                       "budget": res["budget"], "kinds_version": res["kinds_version"],
                       "out": str(out_path) if out_path else None}, 0)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except AssembleError as exc:
        sys.exit(emit("reject", str(exc), 1))

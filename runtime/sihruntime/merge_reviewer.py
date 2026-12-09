"""合并审批员影子批（merge-review-shadow）——三件住本模块。

件1  lint_commit_msg         提交说明固定模板＋机械 lint
                             （接进点：py/taskbook.py check_commit_prefix——台账 close
                               对 commit 信息的既有核法同款位置，接妥后导出供单测）
件2  register_merge_finding  潮汐震荡桥——合并后机械红（门名＋commit＋证据行）
                             经 py/feedback.py register 既有入口入队（三针校验照走，
                             不新造账本、不改 feedback-policy）
件3  影子审阅席              材料包装配 → 席位调用（seat 住政策件，经 make_provider）
                             → 出口解析 → 影子账 append 一行

影子＝只落账不执行：合并的人签流程一字不动（signature.toml 纪律不碰）。

【判据住数据件】闭集／固定句／模板正则／seat／账路径／升级线全读
core/law/merge-review-policy.toml——本模块零私设规则，越集缺段即拒载（fail-closed）。

【骨架材料件】本轮任务形状法重考：绿地转材料件——函数体由施工席填
（桩全部 NotImplementedError）。考题桩 runtime/tests/test_merge_review.py
八道已布景（当前全红）；施工目标＝八道全绿＋件1 接进点接妥＋既有套件不红。
考题面全部夹具化：不真调远端（provider 注入假席）。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import tomllib
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
REPO = boot.repo_root(Path(__file__))
POLICY_PATH = _PATHS.join("core_law", "merge-review-policy.toml")
for _d in boot.import_surface_dirs():
    if _d not in sys.path:
        sys.path.insert(0, _d)
import feedback  # noqa: E402  震荡桥走 py/feedback.py 既有入口（cmd_register 同款）


class MergeReviewPolicyError(Exception):
    """政策件装载失败（缺段／越闭集／形不对——fail-closed）。"""


class ReviewOutputError(ValueError):
    """审阅席出口不合形（越闭集／缺 diff 行引用）——拒收重审。"""


def load_policy(path: Path | None = None) -> dict:
    """装载政策件。缺段／越闭集 raise MergeReviewPolicyError；合形返回全件 dict。

    必验段：exit.values 三值闭集逐字对表；exit.confidence_values 闭集；
    exit.citation_regex 可编译；material.fixed_sentence 非空＋sections 六节齐；
    commit_msg.types 闭集＋pattern 可编译；reviewer.seat 非空；
    shadow_ledger.path 非空；escalate_triggers.path_prefixes 列表。"""
    p = Path(path) if path is not None else POLICY_PATH
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        raise MergeReviewPolicyError(f"政策件不可读：{p}：{e}") from e
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise MergeReviewPolicyError(f"政策件 TOML 形不对：{e}") from e

    def need(section: str, key: str):
        if not isinstance(doc.get(section), dict):
            raise MergeReviewPolicyError(f"缺段：[{section}]")
        if key not in doc[section]:
            raise MergeReviewPolicyError(f"缺键：{section}.{key}")
        return doc[section][key]

    # exit：三值闭集逐字对表＋置信度闭集＋引用正则可编译
    if need("exit", "values") != ["approve", "reject", "escalate"]:
        raise MergeReviewPolicyError(
            f"exit.values 须逐字为出口三值闭集：{need('exit', 'values')!r}")
    if need("exit", "confidence_values") != ["high", "medium", "low"]:
        raise MergeReviewPolicyError(
            f"exit.confidence_values 须逐字为置信度闭集：{need('exit', 'confidence_values')!r}")
    cit = need("exit", "citation_regex")
    if not isinstance(cit, str) or not cit:
        raise MergeReviewPolicyError(f"exit.citation_regex 须非空串：{cit!r}")
    try:
        re.compile(cit)
    except re.error as e:
        raise MergeReviewPolicyError(f"exit.citation_regex 不可编译：{e}") from e

    # material：固定句非空＋六节齐
    fs = need("material", "fixed_sentence")
    if not isinstance(fs, str) or not fs.strip():
        raise MergeReviewPolicyError(f"material.fixed_sentence 须非空：{fs!r}")
    secs = need("material", "sections")
    if (not isinstance(secs, list) or len(secs) != 6
            or not all(isinstance(s, str) and s.strip() for s in secs)):
        raise MergeReviewPolicyError(f"material.sections 须六节齐：{secs!r}")

    # commit_msg：类型闭集＋模板正则可编译
    types = need("commit_msg", "types")
    if (not isinstance(types, list) or not types
            or not all(isinstance(t, str) and t.strip() for t in types)):
        raise MergeReviewPolicyError(f"commit_msg.types 须非空类型闭集：{types!r}")
    pat = need("commit_msg", "pattern")
    if not isinstance(pat, str) or not pat:
        raise MergeReviewPolicyError(f"commit_msg.pattern 须非空串：{pat!r}")
    try:
        re.compile(pat)
    except re.error as e:
        raise MergeReviewPolicyError(f"commit_msg.pattern 不可编译：{e}") from e

    # reviewer／shadow_ledger／escalate_triggers
    seat = need("reviewer", "seat")
    if not isinstance(seat, str) or not seat.strip():
        raise MergeReviewPolicyError(f"reviewer.seat 须非空：{seat!r}")
    lpath = need("shadow_ledger", "path")
    if not isinstance(lpath, str) or not lpath.strip():
        raise MergeReviewPolicyError(f"shadow_ledger.path 须非空：{lpath!r}")
    prefixes = need("escalate_triggers", "path_prefixes")
    if not isinstance(prefixes, list) or not all(isinstance(x, str) for x in prefixes):
        raise MergeReviewPolicyError(
            f"escalate_triggers.path_prefixes 须字符串列表：{prefixes!r}")

    return doc


def lint_commit_msg(msg: str, policy: dict | None = None) -> dict:
    """件1：提交说明固定模板机械 lint（看首行；policy 缺省自载）。

    返回 {"ok": bool, "sample": str | None}——不合形即拒并回正确形样例
    （样例自身必须过同一 lint：lint(sample)["ok"] 为真）。"""
    if policy is None:
        policy = load_policy()
    cm = policy["commit_msg"]
    types = cm["types"]
    pattern = re.compile(cm["pattern"])
    first = (msg or "").splitlines()[0] if (msg or "").splitlines() else ""
    if pattern.match(first):
        return {"ok": True, "sample": None}
    # 正确形样例：类型取政策闭集首值，批号＋一句话固定——样例须自洽过同一 lint
    for t in types:
        candidate = f"{t}: mr-shadow 影子批三件全落"
        if pattern.match(candidate):
            return {"ok": False, "sample": candidate}
    raise MergeReviewPolicyError(
        f"commit_msg 段自相矛盾：types={types!r} 无一能过 pattern={cm['pattern']!r}")


def register_merge_finding(gate: str, commit: str, evidence: str, *,
                           queue: Path | None = None, ledger: Path | None = None) -> dict:
    """件2：潮汐震荡桥薄封装。把合并后机械红映射成 feedback register 条目——
    三针取材：器械针＝门名在 core/law/enforcement-registry.toml 的登记
    （path:节号）；法条锚＋逐字引文／审阅档照三针闭集配齐
    （可参照 core/law/feedback-queue.ndjson 既有合格行的配针法），
    finding 字段载「门名＋commit＋证据行」原文。
    经 py/feedback.py cmd_register 同款入口入队（Ctx 支持换道：queue/ledger
    形参缺省取真仓账，夹具可传临时路径）；三针校验照走，缺针红不吞（原样抛）。
    返回入队行 dict（含 kind="registered"／fb_id／finding）。"""
    # 三针取材（配针法照 core/law/feedback-queue.ndjson 既有合格行）：
    # 针一·法条锚＝门名即法 ID，册名与逐字引文从模型书现读（切片必逐字）；
    # 针二·器械＝门名在执法登记册的登记行（path:节号）；针三·审阅档＝盘上在场的政策件。
    reg = REPO / "core" / "law" / "enforcement-registry.toml"
    doc = tomllib.loads(reg.read_text(encoding="utf-8"))
    entry = next((e for e in doc.get("entry", [])
                  if e.get("fact_id") == gate), None)
    if entry is None:
        raise MergeReviewPolicyError(f"器械针缺：门名 {gate!r} 不在执法登记册 {reg.name}")
    book = str(entry.get("book") or "")
    book_path = REPO / "core" / "mathematical-model" / book
    block, _ = feedback.formula_block(book_path, gate)
    if not block:
        raise MergeReviewPolicyError(
            f"法条锚缺：{gate} 不在册 {book}（模型书无此条）")
    quote = next((ln.strip() for ln in block.splitlines()
                  if ln.strip().startswith("expression = ")), "")
    if not quote:
        raise MergeReviewPolicyError(f"法条锚缺：{book} 内 {gate} 段无 expression 行")
    review = "core/law/merge-review-policy.toml"
    if not (REPO / review).is_file():
        raise MergeReviewPolicyError(f"审阅档缺：{review} 不在盘")
    instrument = f"{reg.relative_to(REPO).as_posix()}:{gate}"
    finding = f"{gate}｜{commit}｜{evidence}"
    ctx = feedback.Ctx(queue=queue, ledger=ledger)
    args = type("Args", (), {
        "fact_id": gate, "book": book, "quote": quote,
        "instrument": instrument, "review": review, "finding": finding,
        "candidate_action": "人裁：合并后机械红按三态归因处置（候办批或升级队列）",
        "batch": "merge-review-shadow",
    })()
    rc = feedback.cmd_register(ctx, args)
    if rc != 0:
        raise MergeReviewPolicyError(
            f"震荡桥入队红（cmd_register 退出码 {rc}）——三针校验未过，原样抛")
    items, _ = feedback.read_chain(ctx.queue)
    row = next(r for r in reversed(items)
               if r.get("finding") == finding and r.get("fb_id"))
    return {**row, "kind": "registered"}


def build_material(spec_summary: str, diff_text: str, diffstat,
                   gate_readings: str, test_readings: str,
                   chain_summary: str, policy: dict | None = None) -> str:
    """件3前半：审阅材料包装配——固定句逐字在材料头（首行），其后按政策件
    material.sections 顺序逐节，节标题用 section 名原词；门禁读数取调用方
    传入的台账现算（不从 diff 文本取）。返回整包 str。"""
    if policy is None:
        policy = load_policy()
    mat = policy["material"]
    sections = mat["sections"]
    bodies = {
        "spec_summary": spec_summary,
        "diff_full": diff_text,
        "diffstat_per_file": "\n".join(str(x) for x in (diffstat or [])),
        "gate_two_readings": gate_readings,
        "test_readings": test_readings,
        "ledger_chain_summary": chain_summary,
    }
    lines = [mat["fixed_sentence"]]
    for name in sections:
        lines.append(f"## {name}")
        lines.append(str(bodies.get(name, "")))
    return "\n".join(lines)


def parse_review_output(raw: str, policy: dict | None = None) -> dict:
    """件3中段：出口解析。raw 允许围栏／散文包裹——机械抽取首个 {...} JSON 块。
    验：verdict 在出口三值闭集；confidence 在置信度闭集；reasons 每条含
    citation_regex 命中（diff 行引用）。越集／缺引用 raise ReviewOutputError。
    合形返回 {"verdict": ..., "confidence": ..., "reasons": [...]}。"""
    if policy is None:
        policy = load_policy()
    exit_ = policy["exit"]
    values = exit_["values"]
    confs = exit_["confidence_values"]
    cit = re.compile(exit_["citation_regex"])
    text = raw or ""
    start = text.find("{")
    if start < 0:
        raise ReviewOutputError(f"出口无 JSON 块：{text[:80]!r}")
    depth, end, in_str, esc = 0, -1, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end < 0:
        raise ReviewOutputError("出口 JSON 块未闭合")
    try:
        doc = json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        raise ReviewOutputError(f"出口 JSON 块解析失败：{e}") from e
    if not isinstance(doc, dict):
        raise ReviewOutputError(f"出口 JSON 块须为对象：{type(doc).__name__}")
    verdict = doc.get("verdict")
    if verdict not in values:
        raise ReviewOutputError(f"verdict 越出口三值闭集：{verdict!r}")
    confidence = doc.get("confidence")
    if confidence not in confs:
        raise ReviewOutputError(f"confidence 越置信度闭集：{confidence!r}")
    reasons = doc.get("reasons")
    if not isinstance(reasons, list) or not reasons:
        raise ReviewOutputError(f"reasons 须非空列表：{reasons!r}")
    for r in reasons:
        if not isinstance(r, str) or not cit.search(r):
            raise ReviewOutputError(f"依据无 diff 行引用：{r!r}")
    return {"verdict": verdict, "confidence": confidence, "reasons": reasons}


def check_escalate(material_text: str, verdict: str, confidence: str,
                   policy: dict | None = None) -> bool:
    """升级线三触发机械现算（影子期只标记不拦截）：材料触碰路径前缀闭集任一
    → True；confidence=low（政策开关开）→ True；diff_over_line 非空才启用
    数值阈值（影子期留空串＝不启用）。"""
    if policy is None:
        policy = load_policy()
    trig = policy["escalate_triggers"]
    material_text = material_text or ""
    for prefix in trig.get("path_prefixes", []):
        if prefix and prefix in material_text:
            return True
    if confidence == "low" and trig.get("confidence_low", False):
        return True
    over = trig.get("diff_over_line", "")
    if over:
        try:
            limit = int(over)
        except ValueError:
            return True
        if len(material_text.splitlines()) > limit:
            return True
    return False


def review_merge(spec_summary: str, diff_text: str, diffstat,
                 gate_readings: str, test_readings: str,
                 chain_summary: str, *,
                 provider=None, policy: dict | None = None,
                 ledger_path: Path | None = None) -> dict:
    """件3主入口：装配→席位调用→出口解析→升级线标记→影子账 append。

    provider：make_provider 出品之席——.complete(request)->dict，末响应文本取
    resp["text"]（providers 现役协议）；考题面注入假席，不真调远端。
    seat／影子账路径读政策件（ledger_path 形参仅供夹具换道）。
    影子账一行至少带：seat／model（provider.name）／verdict／confidence／
    review_hash（模型原文 sha16）／escalate（bool）／human_verdict（留空串——
    人签实判列）／ts。
    返回 {"verdict": ..., "confidence": ..., "escalate": ..., "row": ...}。"""
    if policy is None:
        policy = load_policy()
    if provider is None:
        raise MergeReviewPolicyError("provider 缺：影子审阅席须注入席位（make_provider 出品）")
    material = build_material(spec_summary, diff_text, diffstat, gate_readings,
                              test_readings, chain_summary, policy)
    resp = provider.complete({"seat": policy["reviewer"]["seat"], "material": material})
    raw = (resp or {}).get("text", "")
    parsed = parse_review_output(raw, policy)
    escalate = check_escalate(material, parsed["verdict"], parsed["confidence"], policy)
    row = {
        "seat": policy["reviewer"]["seat"],
        "model": getattr(provider, "name", ""),
        "verdict": parsed["verdict"],
        "confidence": parsed["confidence"],
        "review_hash": hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16],
        "escalate": escalate,
        "human_verdict": "",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    path = Path(ledger_path) if ledger_path is not None \
        else REPO / policy["shadow_ledger"]["path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"verdict": parsed["verdict"], "confidence": parsed["confidence"],
            "escalate": escalate, "row": row}

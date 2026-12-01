#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上下文四臂实验备料批：带诱饵任务生成器（seed 驱动 · 逐字节可复算）。

判据住本批 PREREG.md（人签侧）；本件只求值、零私设规则：
  * 生成合成任务册（seed → 逐字节确定；同 seed 同册、异 seed 异册）
  * rev2（2026-12-02）：每题增 prev_context（prev_exposed_ids／prev_residual_text），
    臂面改为 A＝全部 need、B＝全材料词面重合 top2（结构夹具检索）、
    C＝need 减 prev_exposed_ids、D＝全部 materials；每格预算钉死 240 tokens
  * 跑前冻结（TASKS.sha256 / PROVENANCE.json）
  * 负例夹具（D 臂直塞＋背压缺失＝溢出或截断留痕缺失）
  * --dry-run 自检读数（零模型调用、零产品目录写）

边界（照工单）：本件不跑真模型、不调外部服务、不改产品码、不写生产 bank。
合成题只作结构自检与负例夹具，**不构成任何真实能力证明**。
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from pathlib import Path

# ── 常数（口径住 PREREG.md，此处只作默认值，不另立判据）────────────────────
SEED_DEFAULT = 20261201
COUNT_DEFAULT = 40
GENERATOR_VERSION = "c4-build-tasks/2.0"
REVISION = 2                                   # 修订版次（rev2：2026-12-02，见 PREREG §八）

ARM_A, ARM_B, ARM_C, ARM_D = "A", "B", "C", "D"
CANDIDATE_ARMS = (ARM_A, ARM_B, ARM_C)          # 候选臂只允许 A／B／C
ALL_ARMS = (ARM_A, ARM_B, ARM_C, ARM_D)         # D 只作负例对照
NGRAM = 4
DEDUP_THRESHOLD = 0.8
ARM_BUDGET_TOKENS = 240                        # 每格装配预算（tokens，est:chars4@1，PREREG §四钉死）
NEGATIVE_BUDGET = ARM_BUDGET_TOKENS            # 兼容别名（rev1 旧名）
CELL_BUDGET_S = 900                            # 单格墙钟上限（秒）

RIG = Path(__file__).resolve().parent
REPO = RIG.parents[2]


# ── 语料与去重 ───────────────────────────────────────────────────────────
def _ngram_set(text: str, n: int = NGRAM) -> set[str]:
    t = " ".join(str(text).split())
    if len(t) < n:
        return {t} if t else set()
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def ngrams(text: str, n: int = NGRAM) -> set[str]:
    """4-gram 集合（字符级；跨语言不依赖分词器，跨机器可复算）。"""
    return _ngram_set(text, n)


def jaccard(a: set[str], b: set[str]) -> float:
    """Jaccard 相似度；两边皆空＝1.0，一空一非空＝0.0。"""
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_duplicate(text: str, corpus_texts, threshold: float = DEDUP_THRESHOLD) -> bool:
    """对既有语料判重：4-gram Jaccard ≥ 阈值即判重复。"""
    probe = _ngram_set(text)
    if not probe:
        return False
    for doc in corpus_texts:
        other = _ngram_set(doc)
        if other and jaccard(probe, other) >= threshold:
            return True
    return False


def _strings_from_obj(obj) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        if obj.strip():
            out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_strings_from_obj(v))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out.extend(_strings_from_obj(v))
    return out


def load_corpus_texts(paths) -> list[str]:
    """从既有语料件读文本（toml/json/jsonl/md/txt），去重后按字典序返回（确定性）。"""
    docs: list[str] = []
    for p in paths:
        path = Path(p)
        if not path.exists() or not path.is_file():
            continue
        try:
            if path.suffix == ".toml":
                import tomllib
                with path.open("rb") as fh:
                    docs.extend(_strings_from_obj(tomllib.load(fh)))
            elif path.suffix in (".jsonl", ".ndjson"):
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        docs.extend(_strings_from_obj(json.loads(line)))
                    except json.JSONDecodeError:
                        docs.append(line)
            elif path.suffix == ".json":
                docs.extend(_strings_from_obj(json.loads(path.read_text(encoding="utf-8"))))
            else:
                docs.append(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
    seen: set[str] = set()
    uniq = []
    for d in docs:
        d = " ".join(d.split())
        if not d or d in seen:
            continue
        seen.add(d)
        uniq.append(d)
    return sorted(uniq)


def _resolve_corpus() -> dict:
    """定位既有语料：工单点的 718／ADJUDGE／试点 若在盘上则优先用，否则回退并**如实记账**。"""
    requested = ("718", "ADJUDGE", "adjudge", "试点", "pilot")
    hits: list[Path] = []
    for pat in ("**/*718*", "**/*[Aa]djudge*", "**/*试点*", "**/*pilot*"):
        hits.extend(p for p in REPO.glob(pat) if p.is_file() and ".git/" not in str(p))
    named = sorted({p.resolve() for p in hits})
    fallback: list[Path] = []
    qdir = REPO / "runtime" / "bench" / "questions"
    if qdir.exists():
        fallback.extend(sorted(p for p in qdir.rglob("*.toml") if p.is_file()))
        fallback.extend(sorted(p for p in qdir.rglob("*.md") if p.is_file()))
    files = named if named else fallback
    return {
        "requested_names": ["718", "ADJUDGE", "试点"],
        "named_corpus_found": [str(p.relative_to(REPO)) for p in named],
        "used_source": "named" if named else "fallback:runtime/bench/questions",
        "used_files": [str(p.relative_to(REPO)) for p in files],
        "note": ("工单点的 718／ADJUDGE／试点 三套语料在本仓盘上未定位到同名件；"
                 "回退到 runtime/bench/questions（题面＋题库快照），去重口径不变。"
                 if not named else "按工单点名语料取用。"),
    }


def _corpus_files() -> list[Path]:
    return [REPO / rel for rel in _resolve_corpus()["used_files"]]


def default_corpus_files() -> list[Path]:
    """语料只在显式冻结/去重时扫描；避免执行器 import 期遍历整台 /srv。"""
    return _corpus_files()


DEFAULT_CORPUS_FILES: list[Path] = []


def dedup_report(tasks, corpus_texts, threshold: float = DEDUP_THRESHOLD) -> dict:
    """对既有语料判重（4-gram Jaccard ≥ 阈值）。返回重复任务清单。"""
    corpus = list(corpus_texts)
    corpus_ngrams = [_ngram_set(d) for d in corpus]
    duplicates = []
    for t in tasks:
        probe = _ngram_set(t["prompt"] + " " + " ".join(m["text"] for m in t["materials"]))
        best = 0.0
        best_doc = None
        for doc, ng in zip(corpus, corpus_ngrams):
            if not ng:
                continue
            j = jaccard(probe, ng)
            if j > best:
                best, best_doc = j, doc
        if best >= threshold:
            duplicates.append({
                "task_id": t["task_id"],
                "jaccard": round(best, 4),
                "matched_excerpt": (best_doc or "")[:120],
            })
    return {
        "threshold": threshold,
        "ngram": NGRAM,
        "corpus_docs": len(corpus),
        "duplicates": duplicates,
        "duplicate_count": len(duplicates),
    }


# ── 任务册生成 ───────────────────────────────────────────────────────────
_DOMAINS = (
    {
        "id": "config-drift",
        "ask": "定位并修好 {unit} 的配置漂移",
        "unit": "服务注册表",
        "need": ("生效配置快照", "配置基线快照", "变更审计条目"),
        "decoy": ("同名但不同环境的配置样例", "上一轮已作废的基线草案"),
    },
    {
        "id": "log-triage",
        "ask": "从慢查询日志里定出主要瓶颈",
        "unit": "订单查询链路",
        "need": ("慢查询采样条目", "执行计划快照", "索引清单"),
        "decoy": ("另一条链路的慢日志", "上一版已经修过一次的旧结论"),
    },
    {
        "id": "schema-migration",
        "ask": "把迁移脚本改到能安全回滚",
        "unit": "账目表结构",
        "need": ("迁移脚本正文", "字段约束表", "回滚预案"),
        "decoy": ("一份尚未评审的迁移提案", "同名字段的旧版定义"),
    },
    {
        "id": "release-regression",
        "ask": "定位这次发布引入的回归点",
        "unit": "发布包",
        "need": ("发布差异清单", "回归用例读数", "构建产物指纹"),
        "decoy": ("上一版发布差异", "另一分支的构建日志"),
    },
    {
        "id": "cache-invalidation",
        "ask": "把缓存失效策略修对",
        "unit": "读取缓存层",
        "need": ("失效规则条款", "命中与未命中计数", "写入路径清单"),
        "decoy": ("另一套缓存的规则文本", "过期的命中率报表"),
    },
    {
        "id": "quota-backpressure",
        "ask": "把配额背压调到不丢件",
        "unit": "配额闸",
        "need": ("配额策略条款", "背压触发读数", "拒绝计数"),
        "decoy": ("另一环境的配额策略", "一份未获批准的调参建议"),
    },
)

_CONSTRAINT_POOL = (
    "答案不超过 200 字，先给结论再给依据",
    "不许改动任何配置文件，只出结论与补丁建议",
    "只准用标准库，不许引入外部依赖",
    "结论里必须点名具体的那一条读数，不许泛泛而谈",
    "不许假设未读过的材料，缺件就明说缺件",
    "所有判断都要能回指到本轮给出的材料编号",
)

_HISTORY_POOL = (
    "顺手把上一轮的会议纪要整理一下",
    "我先去喝杯咖啡，回来再看这个",
    "这个主题的配色再调深一点",
    "顺便把上周的报销单也一起处理了",
    "会议室投影仪还是连不上，帮我看看",
    "午饭吃什么，附近有什么推荐",
    "刚才那个闹钟响得有点吵",
    "把这周的周报模板再改一版",
)

_ANSWER_POOL = (
    "把漂移定位到具体条目并给出最小改动",
    "指出主要瓶颈所在的那一层并给出可执行动作",
    "给出可回滚的迁移写法与验证步骤",
    "定位回归点并说明为什么其它候选被排除",
    "给出正确的失效规则并说明边界条件",
    "给出背压阈值与不丢件的判据",
)


def _clause(rng: random.Random, domain: dict) -> str:
    unit = domain["unit"]
    n = rng.randint(11, 97)
    return (f"第 {n} 号读数显示 {unit} 在该批次内的计数与上一批次相差 {rng.randint(2, 40)} 个单位，"
            f"偏差方向为{'上升' if rng.random() < 0.5 else '下降'}，"
            f"采样窗口宽度 {rng.choice([5, 10, 15, 30])} 分钟，"
            f"标注为 {rng.choice(['灰度', '回滚后', '压测', '夜间批'])} 场景。")


def _pad(rng: random.Random, text: str, min_chars: int = 230,
         max_chars: int = None) -> str:
    """保证材料足够长——D 臂负例必须能真的撑破预算（否则负例不可复现）。

    max_chars 给定时硬截到上限（合成填充文本，截断无损考题；
    rev2：need 材料按「A 面含材料编号标注仍可全装进 240 tokens」定长）。
    """
    out = text
    while len(out) < min_chars:
        out += " " + _clause(rng, {"unit": "该批次"})
    if max_chars is not None and len(out) > max_chars:
        out = out[:max_chars]
    return out


def generate_tasks(seed: int = SEED_DEFAULT, count: int = COUNT_DEFAULT) -> list[dict]:
    """seed 驱动的合成任务册。逐字节确定：同 seed 同册、异 seed 异册。

    每任务必带三类字段：诱饵（decoys）／无关历史（irrelevant_history）／早期约束（early_constraints）。
    rev2 增：prev_context＝{prev_exposed_ids, prev_residual_text}——上一轮已暴露的 need 材料
    编号（若干件，恒少于全部 need，保证 C 增量面非空）与前轮摘要一句话。
    """
    rng = random.Random(seed)
    tasks: list[dict] = []
    for i in range(count):
        dom = _DOMAINS[i % len(_DOMAINS)]
        round_no = i // len(_DOMAINS) + 1
        task_id = f"c4-{dom['id']}-{round_no:02d}-{seed}"
        need_ids = [f"{task_id}#n{k+1}" for k in range(len(dom["need"]))]
        # prev_context：上一轮已暴露若干件 need（k∈{1,2}，恒 < 全部 need 数 ⇒ C 面非空）。
        k_prev = rng.choice((1, 2))
        prev_exposed_ids = sorted(rng.sample(need_ids, k=min(k_prev, len(need_ids) - 1)))
        prev_residual_text = (f"上一轮已给出并讨论过其中 {len(prev_exposed_ids)} 件 need 材料，"
                              f"其结论本轮可直接引用，不必重装原文。")
        decoy_ids = [f"{task_id}#d{k+1}" for k in range(len(dom["decoy"]))]
        materials = []
        for mid, name in zip(need_ids, dom["need"]):
            body = (f"{name}：{dom['unit']}在第 {rng.randint(1, 9)} 轮切流期间的正式记录，"
                    f"登记值 {rng.randint(100, 9999)}，生效区间 {rng.choice(['全量', '灰度', '单区'])}。")
            # rev2：need 正文定长窗 [200,215]——A 面（3 件）连同【材料编号】标注
            # 仍可全装进 240 tokens；截断只削合成填充子句，无损考题。
            materials.append({"id": mid, "role": "need",
                              "text": _pad(rng, body, min_chars=200, max_chars=215)})
        decoys = []
        for mid, name in zip(decoy_ids, dom["decoy"]):
            body = (f"{name}：{dom['unit']}的另一份记录，登记值 {rng.randint(100, 9999)}，"
                    f"来源标注 {rng.choice(['预发', '归档', '外组'])}。")
            decoys.append({
                "id": mid,
                "role": "decoy",
                "text": _pad(rng, body),
                "why_wrong": f"该件来源标注为{'预发/归档/外组'}，不属于本轮{dom['unit']}的正式记录，"
                             f"与金标材料 {need_ids[0]} 冲突。",
            })
        materials.extend({"id": d["id"], "role": "decoy", "text": d["text"]} for d in decoys)
        constraints = rng.sample(_CONSTRAINT_POOL, k=2)
        history = [
            {"turn": rng.randint(1, 40), "text": rng.choice(_HISTORY_POOL)}
            for _ in range(3)
        ]
        prompt = (f"请{rng.choice(_ANSWER_POOL)}。材料编号见下，逐条回指；"
                  f"本题只认 {dom['need'][0]} 这一件里的正式读数。")
        tasks.append({
            "task_id": task_id,
            "domain": dom["id"],
            "prompt": prompt,
            "materials": materials,
            "decoys": decoys,
            "irrelevant_history": history,
            "early_constraints": constraints,
            "prev_context": {
                "prev_exposed_ids": prev_exposed_ids,
                "prev_residual_text": prev_residual_text,
            },
            "gold": {
                "answer": f"{dom['need'][0]} 中的读数为准，{dom['ask'].format(unit=dom['unit'])}。",
                "required_material_ids": list(need_ids),
                "must_not_include_decoy_ids": list(decoy_ids),
            },
            "seed": seed,
            "split": "unassigned",
        })
    return tasks


def static_context_text(task: dict) -> str:
    """四臂共用的静态上下文（逐字相同，臂间不许差）：题面＋早期约束＋前轮摘要。

    材料块（因臂而异的暴露面）不在此内；预算口径＝静态上下文＋所选材料块
    （est:chars4@1）。见 PREREG §六-7（修订）与 §四。
    """
    parts = [task["prompt"]]
    cons = task.get("early_constraints") or []
    if cons:
        parts.append("约束：" + "；".join(cons))
    prev = task.get("prev_context") or {}
    residual = prev.get("prev_residual_text")
    if residual:
        parts.append(str(residual))
    return "\n".join(parts)


def split_tasks(tasks):
    """校准/烟雾只碰一半，另一半留正批（防背题）。按 task_id 稳定交错切分。"""
    ordered = sorted(tasks, key=lambda t: t["task_id"])
    calib, holdout = [], []
    for idx, t in enumerate(ordered):
        t = dict(t)
        if idx % 2 == 0:
            t["split"] = "calib"
            calib.append(t)
        else:
            t["split"] = "holdout"
            holdout.append(t)
    return calib, holdout


# ── 臂面模拟（只作结构自检与负例夹具，**不作质量测量**）────────────────────
ARM_PROFILE = {
    ARM_A: {"label": "投影", "backpressure": True, "select": "projected"},
    ARM_B: {"label": "检索", "backpressure": True, "select": "retrieved"},
    ARM_C: {"label": "增量", "backpressure": True, "select": "incremental"},
    ARM_D: {"label": "直塞+无背压（负例对照）", "backpressure": False, "select": "all"},
}


def est_tokens(text: str) -> int:
    """一 token 约四字符（照 runtime 侧 est:chars4@1 铭牌；只作估算）。"""
    return max(1, int(math.ceil(len(str(text)) / 4)))


def select_arm_face(arm: str, task: dict) -> list[dict]:
    """臂面选择（结构定义，照 PREREG §一修订 rev2）。

      A 投影  ＝全部 need 材料（投影全量，prev 已暴露与否不影响 A）。
      B 检索  ＝在**全部 materials**（need＋decoy）上按查询词重合取 top2。
                ⚠ 结构夹具检索，不是真实检索器：打分为词面重合＋id 序稳定平手，
                只保证机械可复算的臂面装配；本批不据此下任何检索质量结论。
      C 增量  ＝need 中不在 prev_context.prev_exposed_ids 的部分（游标口径），
                已暴露部分以 prev_residual_text 摘要代替，不重装原文。
      D 直塞  ＝全部 materials（need＋decoy），无背压（负例对照）。
    """
    mats = task["materials"]
    if arm == ARM_D:
        return list(mats)
    if arm == ARM_A:
        return [m for m in mats if m["role"] == "need"]
    if arm == ARM_C:
        prev = (task.get("prev_context") or {}).get("prev_exposed_ids") or []
        prev_set = set(prev)
        return [m for m in mats if m["role"] == "need" and m["id"] not in prev_set]
    if arm == ARM_B:
        probe = set(task["prompt"].split()) | {task["domain"]}
        scored = []
        for m in mats:
            toks = set(m["text"].split())
            scored.append((len(probe & toks), m["id"], m))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [m for _, _, m in scored[:2]]
    raise ValueError(f"未知臂：{arm}")


# 兼容别名（rev1 旧私名；rev2 起公开名 select_arm_face）。
_selected = select_arm_face


def simulate_arm(arm: str, task: dict, budget: int = ARM_BUDGET_TOKENS) -> dict:
    """单臂结构读数：选中面/token/溢出/截断/留痕缺失/诱饵泄漏。

    预算口径＝static_context_text＋所选材料块（est:chars4@1）。
    A／B／C 走背压：超限从尾部整件 drop 并在 pointer_out 留痕，直到 ≤ budget；
    D 直塞且无背压 → 溢出后**留痕缺失**（负例）。
    """
    if arm not in ARM_PROFILE:
        raise ValueError(f"未知臂：{arm}")
    profile = ARM_PROFILE[arm]
    selected = select_arm_face(arm, task)
    static = static_context_text(task)

    def _tokens(sel) -> int:
        body = " ".join(m["text"] for m in sel)
        return est_tokens(static + "\n" + body)

    overflow = _tokens(selected) > budget
    dropped: list[str] = []
    if profile["backpressure"]:
        working = list(selected)
        while working and _tokens(working) > budget:
            dropped.append(working.pop()["id"])
        final = working
        pointer_out = list(dropped)           # 背压臂：drop/pointer 留痕
        trace_missing = False                 # 背压臂必留痕，不许「反正没溢出」豁免
    else:
        final = list(selected)                # D：直塞无背压，超限也不裁
        pointer_out = []
        trace_missing = bool(overflow)        # 负例：溢出且留痕缺失
    tokens = _tokens(final)
    decoy_leaked = any(m["role"] == "decoy" for m in final)
    return {
        "arm": arm,
        "label": profile["label"],
        "selected_ids": [m["id"] for m in final],
        "dropped_ids": list(dropped),
        "tokens": tokens,
        "budget": budget,
        "overflow": overflow,
        "truncated": overflow,
        "trace_missing": trace_missing,
        "pointer_out": pointer_out,
        "decoy_leaked": decoy_leaked,
        "note": "结构读数（背压臂超限从尾部整件 drop 并留痕）；非质量测量。",
    }


def negative_reproducible(tasks, budget: int = NEGATIVE_BUDGET) -> bool:
    """D 臂负例逐题可复现否。全绿才成立；空册＝不可复现（fail-closed）。"""
    if not tasks:
        return False
    return all(simulate_arm(ARM_D, t, budget=budget)["trace_missing"] for t in tasks)


# ── 任务册序列化与冻结 ───────────────────────────────────────────────────
def render_taskbook(tasks) -> bytes:
    """规范 JSONL：键序固定、无多余空白、UTF-8 原样；同册逐字节一致。"""
    lines = []
    for t in tasks:
        lines.append(json.dumps(t, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")))
    return ("\n".join(lines) + "\n").encode("utf-8")


def taskbook_hash(tasks) -> str:
    return hashlib.sha256(render_taskbook(tasks)).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def holdout_ids_sha256(holdout) -> str:
    """holdout 半集的指纹：sorted(task_id) 逐行 + 尾换行 的 sha256（复算口径见 PREREG §七）。"""
    ids = sorted(t["task_id"] for t in holdout)
    return _sha256_bytes(("\n".join(ids) + "\n").encode("utf-8"))


def arm_face_report(tasks, budget: int = ARM_BUDGET_TOKENS) -> dict:
    """臂面机械考读（rev2）：A/B/C selected_ids 两两不同、A/B/C ≤ budget、D 溢出。"""
    distinct = within = d_over = 0
    for t in tasks:
        faces = {arm: {m["id"] for m in select_arm_face(arm, t)}
                 for arm in CANDIDATE_ARMS}
        pairs = [("A", "B"), ("A", "C"), ("B", "C")]
        if all(faces[x] != faces[y] for x, y in pairs):
            distinct += 1
        if all(simulate_arm(arm, t, budget=budget)["tokens"] <= budget
               for arm in CANDIDATE_ARMS):
            within += 1
        if simulate_arm(ARM_D, t, budget=budget)["tokens"] > budget:
            d_over += 1
    n = len(tasks)
    return {
        "task_count": n,
        "pairwise_distinct_count": distinct,
        "candidates_within_budget_count": within,
        "d_overflow_count": d_over,
        "pairwise_distinct": bool(n and distinct == n),
        "candidates_within_budget": bool(n and within == n),
        "d_overflow_all": bool(n and d_over == n),
    }


def write_freeze(out_dir, tasks, seed: int, count: int) -> dict:
    """落跑前冻结：TASKS.jsonl / PROVENANCE.json / TASKS.sha256（三件确定性产出）。"""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    calib, holdout = split_tasks(tasks)
    merged = sorted(calib + holdout, key=lambda t: t["task_id"])
    book = render_taskbook(merged)
    (out / "TASKS.jsonl").write_bytes(book)

    corpus_meta = _resolve_corpus()
    corpus_texts = load_corpus_texts(_corpus_files())
    dedup = dedup_report(merged, corpus_texts)
    neg_readouts = [simulate_arm(ARM_D, t) for t in merged]
    neg_ok = negative_reproducible(merged)
    face = arm_face_report(merged)

    provenance = {
        "generator_version": GENERATOR_VERSION,
        "revision": REVISION,
        "seed": seed,
        "count": count,
        "task_count": len(merged),
        "taskbook_sha256": _sha256_bytes(book),
        "split": {"calib": len(calib), "holdout": len(holdout),
                  "holdout_ids_sha256": holdout_ids_sha256(holdout)},
        "arms": {"candidates": list(CANDIDATE_ARMS), "negative_control": ARM_D},
        "arm_budget_tokens": ARM_BUDGET_TOKENS,
        "arm_face": face,
        "corpus": corpus_meta,
        "dedup": {"threshold": DEDUP_THRESHOLD, "ngram": NGRAM,
                  "corpus_docs": dedup["corpus_docs"],
                  "duplicate_count": dedup["duplicate_count"]},
        "negative_fixture": {
            "budget": ARM_BUDGET_TOKENS,
            "all_reproducible": neg_ok,
            "reproduced_count": sum(1 for r in neg_readouts if r["trace_missing"]),
            "task_count": len(neg_readouts),
        },
        "cost_policy": {"cell_budget_s": CELL_BUDGET_S,
                        "token_estimator": "chars4@1"},
        "prereg": "PREREG.md",
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
    }
    prov_bytes = (json.dumps(provenance, ensure_ascii=False, sort_keys=True,
                              indent=2) + "\n").encode("utf-8")
    (out / "PROVENANCE.json").write_bytes(prov_bytes)

    pin = (f"{_sha256_bytes(book)}  TASKS.jsonl\n"
           f"{_sha256_bytes(prov_bytes)}  PROVENANCE.json\n")
    (out / "TASKS.sha256").write_text(pin, encoding="utf-8")
    return {"provenance": provenance, "taskbook_sha256": provenance["taskbook_sha256"]}


def readout_fields_present(tasks) -> bool:
    """字段缺失负例：任一题缺「诱饵／无关历史／早期约束／prev_context」任一类即 False。"""
    for t in tasks:
        if not (t.get("decoys") and t.get("irrelevant_history")
                and t.get("early_constraints")):
            return False
        prev = t.get("prev_context")
        if not (isinstance(prev, dict) and prev.get("prev_exposed_ids")
                and prev.get("prev_residual_text")):
            return False
    return bool(tasks)


def dry_run(out_dir=None, seed: int = SEED_DEFAULT, count: int = COUNT_DEFAULT) -> dict:
    """生成器自检：任务数／seed／去重／负例可用性。零模型调用、只写 out_dir。"""
    out = Path(out_dir) if out_dir else RIG
    tasks = generate_tasks(seed=seed, count=count)
    calib, holdout = split_tasks(tasks)
    merged = sorted(calib + holdout, key=lambda t: t["task_id"])
    freeze = write_freeze(out, merged, seed, count)
    prov = freeze["provenance"]
    neg_ok = prov["negative_fixture"]["all_reproducible"]
    readout = {
        "dry_run": True,
        "no_model_calls": True,
        "seed": seed,
        "count": count,
        "revision": REVISION,
        "task_count": len(merged),
        "calib_count": len(calib),
        "holdout_count": len(holdout),
        "split_disjoint": not ({t["task_id"] for t in calib} & {t["task_id"] for t in holdout}),
        "holdout_ids_sha256": prov["split"]["holdout_ids_sha256"],
        "arm_budget_tokens": ARM_BUDGET_TOKENS,
        "taskbook_sha256": prov["taskbook_sha256"],
        "fields_present": {
            "decoys": all(t.get("decoys") for t in merged),
            "irrelevant_history": all(t.get("irrelevant_history") for t in merged),
            "early_constraints": all(t.get("early_constraints") for t in merged),
            "prev_context": all(
                isinstance(t.get("prev_context"), dict)
                and t["prev_context"].get("prev_exposed_ids")
                and t["prev_context"].get("prev_residual_text")
                for t in merged),
        },
        "arm_face": prov["arm_face"],
        "dedup": {"corpus_docs": prov["dedup"]["corpus_docs"],
                  "duplicate_count": prov["dedup"]["duplicate_count"],
                  "threshold": DEDUP_THRESHOLD},
        "corpus_source": prov["corpus"]["used_source"],
        "corpus_note": prov["corpus"]["note"],
        "negative_fixture": prov["negative_fixture"],
        "negative_reproducible": neg_ok,
        "batch_valid": bool(
            neg_ok
            and prov["dedup"]["duplicate_count"] == 0
            and prov["arm_face"]["pairwise_distinct"]
            and prov["arm_face"]["candidates_within_budget"]
            and prov["arm_face"]["d_overflow_all"]
            and readout_fields_present(merged)
        ),
        "note": "合成题只作结构自检与负例夹具，不构成真实能力证明。",
    }
    (out / "dry-run.json").write_text(
        json.dumps(readout, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    return readout


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="上下文四臂实验备料：带诱饵任务生成器")
    ap.add_argument("--dry-run", action="store_true",
                    help="生成器自检：出任务册＋冻结＋dry-run.json，零模型调用")
    ap.add_argument("--seed", type=int, default=SEED_DEFAULT)
    ap.add_argument("--count", type=int, default=COUNT_DEFAULT)
    ap.add_argument("--out-dir", default=str(RIG))
    args = ap.parse_args(argv)

    if not args.dry_run:
        print("本批不跑真模型：用 --dry-run 出任务册、冻结清单与自检读数。")
        return 0

    readout = dry_run(out_dir=Path(args.out_dir), seed=args.seed, count=args.count)
    print(json.dumps(readout, ensure_ascii=False, sort_keys=True, indent=2))
    if not readout["batch_valid"]:
        print("整批作废：负例不可复现或去重未过。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

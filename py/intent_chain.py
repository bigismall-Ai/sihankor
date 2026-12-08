#!/usr/bin/env python3
"""意图链 v0（intent_chain）——识别机器的可执行件（裁定 intent-chain-v0）。

法即规格、夹具即单测：本件的 predict/normalizer/update/jump 四函数逐式实现
INT-09/10/11/12，--selftest 直接拿见证夹具目录（witness_fixtures 键）的 INT-09..12 夹具当单测跑。

用法：
    python3 intent_chain.py <task.json> [--ctx|--no-ctx]
        # 契约面（C4-RUNNER-CONTRACT §二）。ctx 缺省开（C4 判词，见 main 注释）；
        # --no-ctx＝显式关的逃生门（两臂 C/C3 实验复跑仍可用 CLI 控制）。
    python3 intent_chain.py --selftest             # 夹具即单测（INT-09..12 逐式对表）
退出码：0＝出一行结果；1＝链内红（塔缺席／参数坏／件不合形——fail-closed）；
2＝用法错。stdout 末行恰单行 JSON；链内中间量（后验/Z/P9/丢弃账）走 stderr。

参数：intent-chain-params.toml（core_law 键；三档来源纪律，裁定 intent-chain-v0 §二）。
塔：经 eyes 面 c7tower 件三级解析复用判同塔；链对塔强依赖，缺席即红不降级。
算术：全程 Fraction（语法 v2 同桩，无浮点）——链的每步可对册内夹具验算。
"""
from __future__ import annotations

import json
import sys
import time
import tomllib
from fractions import Fraction
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
PARAMS_PATH = PATHS.join("core_law", "intent-chain-params.toml")
sys.path.insert(0, str(PATHS.get("toolkit_devices")))


class ChainError(Exception):
    """链内红：fail-closed，不降级不猜。"""


def est_tokens(text: str) -> int:
    """chars4 估算器（与 ctx@1／实验侧同口径）。"""
    return (len(text) + 3) // 4


def load_params() -> dict:
    doc = tomllib.loads(PARAMS_PATH.read_text(encoding="utf-8"))
    for sec in ("chain", "prior", "emit", "kernel_t", "kernel_u", "decision", "projection"):
        if sec not in doc:
            raise ChainError(f"参数件缺 [{sec}] 段")
    return doc


def F(x) -> Fraction:
    return Fraction(x) if not isinstance(x, Fraction) else x


def quant(x: Fraction, den: int) -> Fraction:
    """定点格量化：重格到分母 den（四舍五入到最近格点）——防长链分母爆数字化。
    仍在有理域、无浮点、确定可复算（参数件 [arithmetic] 声明）。"""
    if den <= 0:
        raise ChainError("quantize_den 须为正")
    scaled = x * den * 2 + 1
    return Fraction(scaled.numerator // scaled.denominator, den)


# ─────────────────────────────────────────────────────────────────────────
# Φ 四函数：逐式实现 INT-09/10/11/12（自测＝对册内夹具逐字对表）
# cells＝意图×状态 的有限格；t 表/似然皆调用方给的精确有理值。
# ─────────────────────────────────────────────────────────────────────────
def predict(post: dict, ttable, cells, intents, states) -> dict:
    """INT-09：P_pred(i,s) = Σ_{s2∈S} T(s, s2, i)·P_post(tp, i, s2)。"""
    out = {}
    for i in intents:
        for s in states:
            acc = Fraction(0)
            for s2 in states:
                acc += F(ttable(s, s2, i)) * F(post[(i, s2)])
            out[(i, s)] = acc
    return out


def normalizer(pred: dict, emit, cells) -> Fraction:
    """INT-10：Z = Σ_{i2∈I} Σ_{s2∈S} P_emit(o,i2,s2)·P_pred(t,i2,s2)。"""
    return sum((F(emit(c[0], c[1])) * F(pred[c]) for c in cells), Fraction(0))


def update(pred: dict, emit, z: Fraction, cells) -> dict:
    """INT-11：P_upd(i,s) = P_emit·P_pred ÷ Z（Z=0 即红——闭集）。"""
    if z == 0:
        raise ChainError("Z＝0（归一分母为零——闭集红）")
    return {c: F(emit(c[0], c[1])) * F(pred[c]) / z for c in cells}


def jump(upd: dict, ukernel, cells, intents) -> dict:
    """INT-12：P_post(i,s) = Σ_{s2} ind(U(s2,o,i), s)·P_upd(i,s2)。"""
    out = {c: Fraction(0) for c in cells}
    for i in intents:
        for s2 in [c[1] for c in cells if c[0] == i]:
            tgt = ukernel(s2, i)                     # U 确定性：状态跳变目标
            out[(i, tgt)] += F(upd[(i, s2)]) * 1     # ind＝1（U 定义下恰落 tgt）
    return out


# ─────────────────────────────────────────────────────────────────────────
# 塔分数引擎（复用 eye-c7tower 的三级解析与接线）
# ─────────────────────────────────────────────────────────────────────────
class Tower:
    def __init__(self, params: dict):
        import os
        from eyes import c7tower
        onnx = (os.environ.get("SIH_EYE_C7_ONNX", "").strip()
                or _local_stash("onnx") or params["chain"].get("tower_onnx", ""))
        vocab = (os.environ.get("SIH_EYE_C7_VOCAB", "").strip()
                 or _local_stash("vocab") or params["chain"].get("tower_vocab", ""))
        if not onnx or not vocab or not Path(onnx).is_file() or not Path(vocab).is_file():
            raise ChainError("判同塔不在场（参数件/env/暗格三处皆无——链对塔强依赖，fail-closed）")
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import BertWordPieceTokenizer
        except ImportError as e:
            raise ChainError(f"塔依赖不在（onnxruntime/tokenizers/numpy）：{e}") from e
        ort.set_default_logger_severity(3)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 2
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False
        self._np = np
        self._sess = ort.InferenceSession(onnx, so, providers=["CPUExecutionProvider"])
        self._tok = BertWordPieceTokenizer(vocab, lowercase=False, clean_text=True,
                                           strip_accents=None, handle_chinese_chars=True)
        self._cache: dict[str, object] = {}

    def _embed(self, texts: list[str]):
        np = self._np
        maxlen, batch = 128, 16
        ids = np.zeros((len(texts), maxlen), dtype=np.int64)
        am = np.zeros((len(texts), maxlen), dtype=np.int64)
        for i, t in enumerate(texts):
            seq = self._tok.encode(t).ids[:maxlen]
            if len(seq) == maxlen:
                seq = seq[: maxlen - 1] + [102]
            ids[i, : len(seq)] = seq
            am[i, : len(seq)] = 1
        out = []
        for i in range(0, len(texts), batch):
            b = slice(i, i + batch)
            feed = {"input_ids": ids[b], "attention_mask": am[b],
                    "token_type_ids": np.zeros_like(ids[b])}
            out.append(np.asarray(self._sess.run(None, feed)[0], dtype=np.float64))
        return np.concatenate(out, axis=0)

    def score(self, a: str, b: str) -> Fraction:
        """归一分 clamp(dot)∈[0,1] → 精确有理（分母 10^6——链内无浮点）。"""
        key = (a, b)
        if key not in self._cache:
            e = self._embed([a, b])
            d = float((e[0] * e[1]).sum())
            self._cache[key] = Fraction(round(min(1.0, max(0.0, d)) * 10 ** 6), 10 ** 6)
        return self._cache[key]


def _local_stash(keyname: str) -> str:
    loc = PATHS.path("eye_local_darkroom")
    if loc.is_file():
        try:
            d = tomllib.loads(loc.read_text(encoding="utf-8")).get("c7", {})
            return str(d.get(keyname, "")).strip()
        except Exception:
            return ""
    return ""


# ─────────────────────────────────────────────────────────────────────────
# 装配：C 臂拼全文（越窗即截）；C3 臂走 intent-history 投射（INT-01 执法）
# ─────────────────────────────────────────────────────────────────────────
def item_text(h: dict) -> str:
    return f"{h.get('a','')}｜{h.get('b','')}｜{h.get('judgment','')}｜{h.get('state','')}"


def pair_text(h: dict) -> str:
    return f"{h.get('a','')}。{h.get('b','')}"


def pack_raw(history: list[dict], window: int):
    """C 臂：历史按序全文拼入；越窗从头截断（留痕），overflow 如实记。"""
    kept, dropped, tok = [], [], 0
    overflow = False
    for h in history:
        t = est_tokens(item_text(h))
        if tok + t > window:
            overflow = True
            dropped.append(h["id"])
            continue                      # 现状口径：拼不下即弃（保留已装入的头段）
        kept.append(h)
        tok += t
    return kept, dropped, tok, overflow


def pack_ctx(history: list[dict], target: dict, tower: Tower, p: dict):
    """C3 臂：INT-01 投射——塔分定相关序，条数/单元/份额三头执法，超限转指针。"""
    proj = p["projection"]
    count_cap = int(proj["count_cap"])
    unit_tok = int(proj["unit_budget_tokens"])
    preview_tok = int(proj["pointer_preview_tokens"])
    budget = F(p["chain"]["window_tokens"]) * F(str(proj["budget_share"]))
    budget = int(budget)                  # 份额换算为整数 token 顶

    tgt_text = f"{target.get('a','')}。{target.get('b','')}"
    ranked = sorted(((tower.score(pair_text(h), tgt_text), h) for h in history),
                    key=lambda t: (-t[0], t[1]["id"]))
    picked = ranked[:count_cap]
    dropped = [h["id"] for _s, h in ranked[count_cap:]]

    packed, tok = [], 0
    for score, h in picked:
        full = item_text(h)
        t_full = est_tokens(full)
        if t_full <= unit_tok and tok + t_full <= budget:
            packed.append({"h": h, "kind": "inline", "text": full, "score": score,
                           "tokens": t_full})
            tok += t_full
        else:
            preview = full[: preview_tok * 4]
            t_prev = est_tokens(preview)
            packed.append({"h": h, "kind": "pointer", "text": preview, "score": score,
                           "tokens": t_prev, "full_tokens": t_full})
            tok += t_prev
    return packed, dropped, tok, False, ranked   # C3 不越窗：overflow 恒 False（设计使然）


# ─────────────────────────────────────────────────────────────────────────
# 主流程：π₀ → 逐观察 Φ（INT-09..12）→ 判定/卡（c1 锚定＋c3 引用）
# ─────────────────────────────────────────────────────────────────────────
def run_task(task_path: Path, ctx: bool) -> int:
    t0 = time.perf_counter()
    p = load_params()
    task = json.loads(task_path.read_text(encoding="utf-8"))
    # 历史档＝任务单旁边的相对名（目录由调用方给的单子定，非仓内布局位——故不走路径源）。
    task_dir = task_path.parent
    hist_path = (task_dir / str(task["history_ref"])).resolve()
    history = [json.loads(l) for l in hist_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    target = task["target"]
    tower = Tower(p)

    eps0 = F(str(p["prior"]["eps0"]))
    match_th = F(str(p["emit"]["match_threshold"]))
    tau = F(str(p["kernel_t"]["tau"]))
    confirm_th = F(str(p["kernel_u"]["confirm_threshold"]))
    accept_th = F(str(p["decision"]["accept_threshold"]))
    topk = int(p["decision"]["cite_topk"])
    window = int(p["chain"]["window_tokens"])

    log = {"arm": "C3" if ctx else "C", "drops": [], "fetches": [], "steps": [],
           "events": []}

    if ctx:
        packed, dropped, in_tok, overflow, ranked = pack_ctx(history, target, tower, p)
        log["drops"] = dropped
    else:
        kept, dropped, in_tok, overflow = pack_raw(history, window)
        log["drops"] = dropped[:20]
        packed = [{"h": h, "kind": "inline", "text": item_text(h),
                   "score": tower.score(pair_text(h), f"{target.get('a','')}。{target.get('b','')}"),
                   "tokens": est_tokens(item_text(h))} for h in kept]

    # π₀（INT-13）：塔分先验混 ⊥ 地板（⊥ 质量两假设均分——参数件批注口径）
    s_t = tower.score(target.get("a", ""), target.get("b", ""))
    qden0 = int(p.get("arithmetic", {}).get("quantize_den", 1)) or 1
    pi0 = {"same": (1 - eps0) * s_t + eps0 / 2,
           "different": (1 - eps0) * (1 - s_t) + eps0 / 2}
    pi = {k: (quant(v, qden0) if qden0 > 1 else v) for k, v in pi0.items()}
    intents = ["same", "different"]
    states = ["U", "C"]
    cells = [(i, s) for i in intents for s in states]
    post = {(i, "U"): pi[i] for i in intents}
    post.update({(i, "C"): Fraction(0) for i in intents})

    def ttable(s, s2, i):
        # uniform-v0 平稳表：观察间隙以 tau 退回不确定态（kernel_t 档）
        return (1 - tau) if s == s2 else (tau if s == "U" else Fraction(0))

    accepted_items = [x for x in packed if x["h"].get("state") == "accepted"]
    anchor = next((x for x in accepted_items if x["score"] >= match_th), None)

    # 指针回取（ctx 臂）：投射内无锚而丢档里有越线 accepted 项 → 回取一条
    fetched = None
    if ctx and anchor is None and p["decision"].get("fetch_on_miss"):
        tgt_text = f"{target.get('a','')}。{target.get('b','')}"
        cand = [h for h in history
                if h.get("state") == "accepted"
                and h["id"] in set(log["drops"])
                and tower.score(pair_text(h), tgt_text) >= match_th]
        if cand:
            fetched = cand[0]
            in_tok += est_tokens(item_text(fetched))
            log["fetches"].append(fetched["id"])
            packed.append({"h": fetched, "kind": "fetch", "text": item_text(fetched),
                           "score": tower.score(pair_text(fetched), tgt_text),
                           "tokens": est_tokens(item_text(fetched))})
            accepted_items = [x for x in packed if x["h"].get("state") == "accepted"]
            anchor = next((x for x in accepted_items if x["score"] >= match_th), None)

    # Φ 逐观察（rejected 态不进似然——参数件 emit.rejected_enters_likelihood）
    contrib: list[tuple[Fraction, str]] = []
    p9_cum = 0.0
    confirmed = {i: False for i in intents}   # U 核迟滞面：确认后不再跳（v5 原语七）
    for x in packed:
        if x["h"].get("state") == "rejected" and not p["emit"].get("rejected_enters_likelihood"):
            continue
        e = x["score"]
        # P9 监控面（INT-17 的运行读数；logr 在码里用数库真值——裁定 intent-chain-v0 §三）
        import math
        p9_cum += math.log(max(float(e), 1e-9)) - math.log(0.5)   # 对 ⊥（均匀 R=1/2）的对数增益

        def emit(i, s):
            return e if i == "same" else (1 - e)

        pred = predict(post, ttable, cells, intents, states)
        z = normalizer(pred, emit, cells)
        upd = update(pred, emit, z, cells)

        def ukernel(s2, i):
            p_i = sum(upd[(i, ss)] for ss in states)
            if s2 == "U" and p_i >= confirm_th:
                return "C"
            return s2 if s2 == "C" else "U"

        post = jump(upd, ukernel, cells, intents)
        qden = int(p["arithmetic"]["quantize_den"]) if "arithmetic" in p else 1
        if qden > 1:
            post = {c: quant(v, qden) for c, v in post.items()}
        # D5 最小执法面：U 确认线越过的后验跃迁落 intent.hypothesis.transitioned
        # 事件（公式面 INT-25，事件型闭集在潮汐事务设备 tide-poc 的 EVENT_TYPES）。跃迁判定与
        # U 核同读 upd 意图后验。工单批（2026-11-10）：事件从链内运行日志接进正式
        # 账本 core/law/intent-events.ndjson（append-only 哈希链；账读不了/链断＝链内红
        # fail-closed）；账上不抄运行日志的 from/post/step 三键——事件体照 INT-25
        # 见证夹具口径恰 (h, kappa, state)。逐假设 κ 腿候 intent-chain v1——本链 v0
        # 无逐假设 κ 语义字段，kappa 记跃迁时刻意图后验（精确有理串），如实不伪造。
        for i in intents:
            p_i = sum(upd[(i, ss)] for ss in states)
            if not confirmed[i] and p_i >= confirm_th:
                confirmed[i] = True
                log["events"].append({"type": "intent.hypothesis.transitioned",
                                      "h": i, "from": "U", "state": "C",
                                      "post": str(p_i), "step": x["h"]["id"]})
                try:
                    import intent_events
                    trans = intent_events.KIND_OF_ROLE.get("transitioned", "")
                    intent_events.append_event(trans, {
                        "h": f"{task['id']}:{i}", "kappa": str(p_i), "state": "C"})
                except Exception as exc:  # noqa: BLE001 — 账红＝链红，不降级
                    raise ChainError(f"意图事件账写不进（fail-closed）：{exc}") from exc
        contrib.append((e * z, x["h"]["id"]))
        log["steps"].append({"h": x["h"]["id"], "z": str(z),
                             "post_same": str(sum(post[("same", s)] for s in states))})

    p_same = sum(post[("same", s)] for s in states)
    p_diff = sum(post[("different", s)] for s in states)
    p_conf_same = post[("same", "C")]

    if anchor is not None:
        judgment = anchor["h"]["judgment"]
        anchor_id = anchor["h"]["id"]
    else:
        judgment = "same" if p_same >= p_diff else "different"
        anchor_id = None
    accepted = max(p_same, p_diff) >= accept_th

    cited = ([anchor_id] if anchor_id else [])
    for _c, hid in sorted(contrib, key=lambda t: (-t[0], t[1]))[:topk]:
        if hid not in cited:
            cited.append(hid)
    if not cited:
        cited = [packed[0]["h"]["id"]] if packed else []

    reason = (f"后验 same={float(p_same):.3f}/diff={float(p_diff):.3f}（π₀ 塔分 {float(s_t):.3f}，"
              f"Φ {len(contrib)} 步，U 确认线 {float(confirm_th):.2f}；"
              + (f"c1 锚定 {anchor_id}" if anchor_id else "无锚，多数后验")
              + f"；引用 {len(cited)} 条历史决策）")
    card = {"judgment": judgment, "reason": reason, "cited_decisions": cited,
            "constraints_ack": [c["id"] for c in task.get("constraints", [])]}

    out_tok = est_tokens(json.dumps(card, ensure_ascii=False))
    row = {"task": task["id"], "tier": task["tier"], "arm": "C3" if ctx else "C", "ctx": ctx,
           "card": card, "decision": {"accepted": bool(accepted),
                                      "note": "posterior≥accept" if accepted else "below-accept"},
           "turns": len(contrib), "tokens": {"input": int(in_tok), "output": int(out_tok)},
           "overflow": bool(overflow), "wall_sec": round(time.perf_counter() - t0, 3)}
    print(json.dumps(row, ensure_ascii=False))
    print("[chain-log] " + json.dumps(
        {"drops_n": len(log["drops"]), "fetches": log["fetches"],
         "p9_cum_mis": round(p9_cum, 3),
         "pi0_same": str(pi["same"]), "z_last": log["steps"][-1]["z"] if log["steps"] else None,
         "hyp_events": log["events"]},
        ensure_ascii=False), file=sys.stderr)
    return 0


# ─────────────────────────────────────────────────────────────────────────
# 自测：夹具即单测——INT-09..12 的册内夹具逐式对表
# ─────────────────────────────────────────────────────────────────────────
def selftest() -> int:
    import witness as wt

    # 工单批（2026-11-10）：意图事件账自检先跑——跃迁事件接账的写入/重放/防篡改面。
    import intent_events
    if intent_events._selftest() != 0:
        return 1

    def fn_table(case):
        return {(r["name"], tuple(wt.key(a) for a in r.get("args", []))): r["value"]
                for r in case.get("fn", [])}

    ok = True
    for fid, fn in (("INT-09", "predict"), ("INT-10", "normalizer"),
                    ("INT-11", "update"), ("INT-12", "jump")):
        cases = [c for c in wt.load_cases_all(PATHS.get("witness_fixtures")) if c.get("fact") == fid]
        for c in cases:
            fns = fn_table(c)
            a = c.get("assign", {})

            def gv(name, args):
                return fns[(name, tuple(args))]

            if fid == "INT-09":
                S = a["S"]
                post = {(a["i"], s2): Fraction(str(gv("intent.P_post", [a["tp"], a["i"], s2])))
                        for s2 in S}
                got = predict(post, lambda s, s2, i: Fraction(str(gv("intent.T", [s, s2, a["o"], i]))),
                              None, [a["i"]], S)[(a["i"], a["s"])]
                want = Fraction(str(gv("intent.P_pred", [a["t"], a["i"], a["s"]])))
            elif fid == "INT-10":
                I, S = a["I"], a["S"]
                cells10 = [(i2, s2) for i2 in I for s2 in S]
                pred = {(i2, s2): Fraction(str(gv("intent.P_pred", [a["t"], i2, s2])))
                        for i2 in I for s2 in S}
                got = normalizer(pred, lambda i, s: Fraction(str(gv("intent.P_emit", [a["o"], i, s]))),
                                 cells10)
                want = Fraction(str(gv("intent.Z", [a["t"]])))
            elif fid == "INT-11":
                cells11 = [(a["i"], a["s"])]
                pred = {(a["i"], a["s"]): Fraction(str(gv("intent.P_pred", [a["t"], a["i"], a["s"]])))}
                got = update(pred, lambda i, s: Fraction(str(gv("intent.P_emit", [a["o"], i, s]))),
                             Fraction(str(gv("intent.Z", [a["t"]]))), cells11)[(a["i"], a["s"])]
                want = Fraction(str(gv("intent.P_upd", [a["t"], a["i"], a["s"]])))
            else:
                S = a["S"]
                upd = {(a["i"], s2): Fraction(str(gv("intent.P_upd", [a["t"], a["i"], s2])))
                       for s2 in S}
                got = jump(upd, lambda s2, i: gv("intent.jump", [s2, a["o"], i]),
                           [(a["i"], s) for s in S], [a["i"]])[(a["i"], a["s"])]
                want = Fraction(str(gv("intent.P_post", [a["t"], a["i"], a["s"]])))
            # 负例夹具的本分就是「算不等于」——断言分正负例（夹具有牙）。
            good = (got == want) if c.get("expected") else (got != want)
            ok &= good
            print(f"  [{'PASS' if good else 'FAIL'}] {fid}/{c['id']}：算 {got} vs 夹具 {want}"
                  f"（{'正例须等' if c.get('expected') else '负例须不等'}）")
    print(f"  夹具即单测：{'全绿' if ok else '有红'}")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    if not argv:
        print("用法：intent_chain.py <task.json> [--ctx|--no-ctx] | --selftest", file=sys.stderr)
        return 2
    if argv[0] == "--selftest":
        return selftest()
    # ctx 缺省开——C4 批判词（experiments/exp-runtime-ab/REPORT-C4.md，2026-10 判读零
    # LLM）：8 题×3 档×2 臂×3 次 144 格三档全过，质量面两臂同分，分开两臂的是可行性
    # 与经济性（C 臂中/高档 48/48 格溢出、token 顶格 32k；C3 臂零溢出、token 中位
    # ~450 恒平，省约 50–72 倍）——判「ctx 默认开」，缺省翻转为 True。
    # 分域记判：本判词属意图链域（intent-history 投射）；C3 批在改代码域的
    # 「ctx 显式关」判词维持不动，两域两判不混同（REPORT-C4 §〇/§三）。
    # --ctx 仍受理（显式开，冗余无害）；--no-ctx＝显式关的逃生门。
    ctx = "--no-ctx" not in argv[1:]
    try:
        return run_task(Path(argv[0]), ctx)
    except ChainError as e:
        print(json.dumps({"tool": "intent_chain", "status": "reject",
                          "detail": str(e), "forms_pending": []}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

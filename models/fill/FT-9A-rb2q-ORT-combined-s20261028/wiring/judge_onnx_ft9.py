#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FT-9 RA-2 · 判等面接线件（编码器 ONNX **进程内嵌直载**，零远端依赖）

**职责切换**（工单 §一.2）：FT-6A 判等面退役 → 本件接手 8232 门卫位。
编码器不再独立服务化，ONNX 直接在本进程内 `InferenceSession` 装载；
填卡职责**不在本件**（仍承 FT-6A，保留到 R-B 交棒）。

**判读口径逐字承 FT-8 出厂件，一处不改**（源：`models/ft8/furnace/deploy/`）：
  - `rust_tokenizer` / `encode_block`  ← `score_quant_ft8furnace.py` L154-172
  - ORT 装载：CPUExecutionProvider｜intra_op_num_threads=2｜inter_op_num_threads=1
  - 编码：batch≤16｜maxlen=128
  - 读数：均值池化已在图内 → `(A*B).sum(-1)` 即 cos（FT-8 全程未再 L2）
  - 分档：`c≥t_hi → same`｜`c<t_lo → different`｜之间 → 弃权(mid)
  - 阈值线：**共形线随件** `assets/thresholds_bo4000_s20261022_cf.json`
    （t_lo/t_hi 全精度 float64 逐字抄录，禁截断）

**红线**：零远端 API（本件只做本地文件读 ＋ 127.0.0.1 回环）／本机 macOS 禁加载
（跑模型走远端 siinfer-si）／判读零 LLM／禁读 experiments/cases/／零 commit。

三种用法（单命令直跑，无管道无 &&）：
  # 1) 自证（装载＋指纹＋三档线自报）
  python3 judge_onnx_ft9.py --mode selfcheck
  # 2) 五门对表（金标 37／混合 200／NLI 护栏）
  python3 judge_onnx_ft9.py --mode score --gold <gold37.json> --val <story-val.jsonl> \
      --exam <exam.jsonl> --json-out <out.json>
  # 3) 起判等面（8232 位，信封照 FT-6A 冻结件）
  python3 judge_onnx_ft9.py --mode serve --port 8232
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import onnxruntime as ort

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")

# ── 出厂件（随件，路径可覆盖；件位＝assets/，分发自包含）─────────────────
# FT-8A 出厂（MOC 2026-10-18 证 FT-8A）后重嵌：bo4000 → C7
DEFAULT_MODEL = os.path.join(ASSETS, "c7-negABC-s20261019_static_int8.onnx")
DEFAULT_THR = os.path.join(ASSETS, "thresholds_c7_negABC-s20261019_cf_clean.json")
DEFAULT_VOCAB_DIR = os.path.join(ASSETS, "vocab")

# ── 编码口径红线（照 FT-8 score_deploy_gate_ft8furnace.py L144-145）──────
MAX_BATCH = 16
MAX_MAXLEN = 128

# ── 五门线（照 FT-8 score_deploy_gate_ft8furnace.py L68-72，跑前冻结）───
GATE_GOLD37_GE = 30
GATE_MIXED200_GE = 0.75
GATE_NLI_GE = 0.7428
GATE_BYTES_LE = 60_000_000


# ════════════════════════════════════════════════════════════════════════
# 以下四个函数**逐字承** `models/ft8/furnace/deploy/score_quant_ft8furnace.py`
# （它逐字承 run_ft8furnace.py）——本件不改一个字，只搬过来。
# ════════════════════════════════════════════════════════════════════════
def rust_tokenizer(base: str):
    from tokenizers import BertWordPieceTokenizer
    return BertWordPieceTokenizer(os.path.join(base, "vocab.txt"),
                                  lowercase=False, clean_text=True,
                                  strip_accents=None, handle_chinese_chars=True)


def encode_block(tok, texts, maxlen: int) -> dict:
    n = len(texts)
    ids = np.zeros((n, maxlen), dtype=np.int64)
    am = np.zeros((n, maxlen), dtype=np.int64)
    for i, t in enumerate(texts):
        seq = tok.encode(t).ids
        seq = seq[:maxlen]
        if len(seq) == maxlen:
            seq = seq[: maxlen - 1] + [102]
        ids[i, : len(seq)] = seq
        am[i, : len(seq)] = 1
    return {"input_ids": ids, "attention_mask": am, "token_type_ids": np.zeros_like(ids)}


def auc(cos, labels):
    """ROC-AUC（Mann-Whitney U）。labels 必先转 numpy 再比 1——
    Python 里 `list(labels) == 1` 是「列表==整数」恒 False，会静默返回错值。"""
    c = np.asarray(cos, dtype=float)
    m = np.asarray(labels) == 1
    o = np.argsort(c); r = np.empty(len(c)); r[o] = np.arange(1, len(c) + 1)
    pos = int(m.sum()); neg = len(c) - pos
    if not pos or not neg: return float("nan")
    return float((r[m].sum() - pos * (pos + 1) / 2) / (pos * neg))


def overlap_coeff(x, y, bins=50):
    lo = min(x.min(), y.min()); hi = max(x.max(), y.max())
    if hi <= lo: return 1.0
    e = np.linspace(lo, hi, bins + 1)
    px, _ = np.histogram(x, bins=e); py, _ = np.histogram(y, bins=e)
    px = px / max(px.sum(), 1); py = py / max(py.sum(), 1)
    return float(np.minimum(px, py).sum())


def geometry(cos, labels):
    c = np.asarray(cos); y = np.asarray(labels)
    pos, neg = c[y == 1], c[y == 0]
    ov = overlap_coeff(pos, neg)
    a = auc(c, y)
    return {"n": len(c), "n_pos": int(len(pos)), "n_neg": int(len(neg)),
            "cos_auc": round(a, 4), "overlap_coeff": round(ov, 4),
            "gates": {"auc_ge_0.90": bool(a >= 0.90), "overlap_le_0.30": bool(ov <= 0.30)},
            "verdict_laikang": bool(a >= 0.90 and ov <= 0.30)}


def gold_score(gold, cos_of_pair, t_lo, t_hi):
    """算分逻辑**逐字承**探针/试点/正式炉（含 syn-same 剔除单列读数）。"""
    sub = {"flip13": True, "stay20": True, "syn_ge1": False,
           "boundary": [None, None], "flip13_n": 0}
    units, passed = [], 0
    n_syn = 0
    passed_excl = 0
    n_excl = 0
    for u in gold:
        ps = cos_of_pair(u)
        if u["target"] == "syn-same":
            ok = any(p >= t_hi for p in ps)
            sub["syn_ge1"] = sub["syn_ge1"] or ok
            n_syn += 1
        else:
            ok = all(p < t_lo for p in ps)
            n_excl += 1
            passed_excl += ok
            if u["target"] == "flip-diff":
                sub["flip13_n"] += 1
                if not ok: sub["flip13"] = False
            if u["target"] == "stay-diff" and not ok: sub["stay20"] = False
            if u["target"] == "boundary-diff":
                sub["boundary"][0 if u["case"] == "K-710" else 1] = ok
        passed += ok
        units.append({"case": u["case"], "target": u["target"], "pass": bool(ok),
                      "cos": [round(float(p), 4) for p in ps]})
    return {"sub_gates": sub, "score": "%d/37" % passed, "passed": passed,
            "pass_line_ge30": bool(passed >= GATE_GOLD37_GE),
            "flip13_subline_pass": bool(sub["flip13"]), "units": units,
            "syn_ge1_is_subgate": False,
            "score_excl_syn": "%d/%d" % (passed_excl, n_excl),
            "passed_excl_syn": passed_excl, "n_units_excl_syn": n_excl,
            "n_syn_same_excluded": n_syn}


def fit_thresholds(cos, labels):
    order = np.argsort(cos)[::-1]
    y = np.array(labels)[order]; c = np.array(cos)[order]
    tp = np.cumsum(y); fp = np.cumsum(1 - y)
    P = max(y.sum(), 1); N = max((1 - y).sum(), 1)
    prec = tp / np.maximum(tp + fp, 1); rec = tp / P
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-12)
    t_best = float(c[int(np.argmax(f1))])
    fpr = fp / N
    ok = np.where(fpr <= 0.02)[0]
    t_fpr = float(c[ok[0]]) if len(ok) else float("inf")
    return t_best, t_fpr


def val_score(cos, labels, t_lo, t_hi):
    c = np.asarray(cos); y = np.asarray(labels)
    hit = sum(1 for cc, yy in zip(c, y) if (cc >= t_hi if yy == 1 else cc < t_lo))
    pos = c[y == 1]; neg = c[y == 0]
    oracle_t = fit_thresholds(c, y)[0]
    oh = sum(1 for cc, yy in zip(c, y) if (cc >= oracle_t) == (yy == 1))
    return {"n": len(c), "acc": round(hit / len(c), 4), "hits": hit,
            "line_ge_0.75": bool(hit / len(c) >= GATE_MIXED200_GE),
            "pos_hits": int((pos >= t_hi).sum()), "pos_n": int(len(pos)),
            "neg_hits": int((neg < t_lo).sum()), "neg_n": int(len(neg)),
            "oracle_thr_acc": round(oh / len(c), 4)}


# ════════════════════════════════════════════════════════════════════════
# 判等面本体（进程内嵌 ONNX 直载）
# ════════════════════════════════════════════════════════════════════════
VERDICT_ACCEPT = "accept_high"
VERDICT_REJECT = "reject_word"
VERDICT_MIDDLE = "middle"

# cos → 概率的校准映射：工单 §五.1.3 明禁「词级阈值直迁」，encoder 路线的
# p_same 须由**在岗故事对 heldout 重标定**得出。本件**未带**该标定件，
# 故 p_same/p_diff 如实出 null，判读依据＝cos＋共形线（verdict 权威）。
# 这是相对 FT-6A decoder 面的**已知信封差**，非静默漂移。
CALIBRATION_NOTE = (
    "p_same/p_diff 出 null：encoder 路线按工单 §五.1.3 禁词级阈值直迁，"
    "须在岗故事对 heldout 重标定后方可给概率；本件未带标定件，"
    "判读依据为 cos ＋ 共形线（verdict 权威）。")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rss_bytes() -> int:
    raw = 0
    import resource
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return raw if sys.platform == "darwin" else raw * 1024


def mib(n) -> float:
    return round(n / (1024 * 1024), 2)


class JudgeFace:
    """判等面：ONNX 进程内嵌直载。构造即装载，之后 verdict() 无网络。"""

    def __init__(self, model: str, thr: str, vocab_dir: str,
                 batch: int = MAX_BATCH, maxlen: int = MAX_MAXLEN,
                 threads: int = 2):
        if batch > MAX_BATCH or maxlen > MAX_MAXLEN:
            raise SystemExit("[fail] 红线：批口须 ≤%d、maxlen ≤%d" % (MAX_BATCH, MAX_MAXLEN))
        self.model, self.batch, self.maxlen = model, batch, maxlen
        th = json.load(open(thr, encoding="utf-8"))
        self.t_lo = float(th["t_lo"])
        self.t_hi = float(th["t_hi"])
        self.thr_path, self.thr_meta = thr, th
        self.tok = rust_tokenizer(vocab_dir)
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        so.inter_op_num_threads = 1
        t0 = time.perf_counter()
        self.sess = ort.InferenceSession(model, so, providers=["CPUExecutionProvider"])
        self.load_sec = time.perf_counter() - t0
        self.s_in = [i.name for i in self.sess.get_inputs()]
        self.s_out = [o.name for o in self.sess.get_outputs()]
        self._lock = threading.Lock()

    # ── 编码 → cos（逐字承 FT-8）────────────────────────────────────────
    def embed(self, texts):
        enc = encode_block(self.tok, texts, self.maxlen)
        outs = []
        for i in range(0, enc["input_ids"].shape[0], self.batch):
            sl = slice(i, min(i + self.batch, enc["input_ids"].shape[0]))
            outs.append(self.sess.run(self.s_out, {k: enc[k][sl] for k in self.s_in})[0])
        return np.concatenate(outs).astype(np.float32)

    def cos_of(self, pairs):
        """pairs: [(a, b), ...] → cos 数组（2n 行布局，A/B 交错）"""
        texts = [t for a, b in pairs for t in (a, b)]
        emb = self.embed(texts)
        A, B = emb[0::2], emb[1::2]
        return (A * B).sum(-1).astype(float)

    def band(self, c: float) -> str:
        """三档律：c≥t_hi→同 / c<t_lo→异 / 之间→弃权（逐字承 FT-8 band()）"""
        if c >= self.t_hi: return VERDICT_ACCEPT
        if c < self.t_lo: return VERDICT_REJECT
        return VERDICT_MIDDLE

    def judge(self, premise: str, hypothesis: str) -> dict:
        t0 = time.perf_counter()
        with self._lock:
            c = float(self.cos_of([(premise, hypothesis)])[0])
        return {"verdict": self.band(c),
                "cos": c,
                "p_same": None, "p_diff": None,
                "p_same_note": CALIBRATION_NOTE,
                "t_lo": self.t_lo, "t_hi": self.t_hi,
                "elapsed": round(time.perf_counter() - t0, 4)}

    def provenance(self) -> dict:
        return {"model": {"path": self.model, "bytes": os.path.getsize(self.model),
                          "mib": mib(os.path.getsize(self.model)),
                          "sha256": sha256(self.model)},
                "thresholds": {"path": self.thr_path, "sha256": sha256(self.thr_path),
                               "t_lo": self.t_lo, "t_hi": self.t_hi,
                               "band_width": self.t_hi - self.t_lo,
                               "fit_basis": self.thr_meta.get("fit_basis"),
                               "status": self.thr_meta.get("status")},
                "runtime": {"load_sec": round(self.load_sec, 3),
                            "rss_load_mib": mib(rss_bytes()),
                            "io": {"in": self.s_in, "out": self.s_out},
                            "provider": "CPUExecutionProvider",
                            "threads": "intra=2 inter=1",
                            "maxlen": self.maxlen, "batch": self.batch,
                            "tokenizer": "rust BertWordPieceTokenizer（vocab.txt 随件）"}}


# ════════════════════════════════════════════════════════════════════════
# 三模式
# ════════════════════════════════════════════════════════════════════════
def jlines(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def do_selfcheck(a) -> int:
    f = JudgeFace(a.model, a.thr, a.vocab_dir)
    prov = f.provenance()
    print(json.dumps(prov, ensure_ascii=False, indent=2, sort_keys=True))
    print("\n[band 自证] t_hi=%.17g  t_lo=%.17g  band=%.17g"
          % (f.t_hi, f.t_lo, f.t_hi - f.t_lo))
    for c, want in ((f.t_hi, VERDICT_ACCEPT), (f.t_hi - 1e-12, VERDICT_MIDDLE),
                    (f.t_lo, VERDICT_MIDDLE), (f.t_lo - 1e-12, VERDICT_REJECT)):
        got = f.band(c)
        print("  c=%.17g → %-11s %s" % (c, got, "OK" if got == want else "!!MISMATCH!!"))
    return 0


def do_score(a) -> int:
    f = JudgeFace(a.model, a.thr, a.vocab_dir)
    prov = f.provenance()
    ex_rows = jlines(a.exam)
    gold = json.load(open(a.gold, encoding="utf-8"))["gold"]
    val_rows = jlines(a.val)

    gold_pairs = [p for u in gold for p in u["pairs"]]
    cos_gold = f.cos_of([(p["a"], p["b"]) for p in gold_pairs])
    cos_val = f.cos_of([(r["a"], r["b"]) for r in val_rows])
    cos_exam = f.cos_of([(r["a"], r["b"]) for r in ex_rows])

    off = [0]
    def cos_of_pair(u):
        ps = cos_gold[off[0]:off[0] + len(u["pairs"])]
        off[0] += len(u["pairs"])
        return [float(x) for x in ps]
    G = gold_score(gold, cos_of_pair, f.t_lo, f.t_hi)

    vy = np.array([int(r["label"]) for r in val_rows])
    V = val_score(cos_val, vy, f.t_lo, f.t_hi)
    VG = geometry(cos_val, vy)

    # NLI 族：正类＝entailment／负类＝contradiction，neutral 一条都不进折算
    # + 标签翻转自证（FT-8 立的强制项：不翻转不许交付）
    lab = [r["label_norm"] for r in ex_rows]
    fam = [r["fam"] for r in ex_rows]
    nl = [i for i in range(len(ex_rows)) if fam[i] == "nli"]
    e_i = [i for i in nl if lab[i] == "entailment"]
    c_i = [i for i in nl if lab[i] == "contradiction"]
    n_i = [i for i in nl if lab[i] == "neutral"]
    e_c, c_c = cos_exam[e_i], cos_exam[c_i]
    y_ec = np.concatenate([np.ones(len(e_c)), np.zeros(len(c_c))])
    nli_auc = auc(np.concatenate([e_c, c_c]), y_ec)
    nli_flip = auc(np.concatenate([e_c, c_c]), 1 - y_ec)
    flip_ok = bool(abs(nli_flip - (1.0 - nli_auc)) < 1e-12)
    nli_block = {"n": len(nl), "n_entailment": len(e_i), "n_contradiction": len(c_i),
                 "n_neutral": len(n_i), "n_neutral_in_fold": 0,
                 "aux_auc_ent_vs_contra": round(nli_auc, 6),
                 "neutral_excluded": True,
                 "label_flip_selfcheck": {"auc_flipped": round(nli_flip, 12),
                                          "one_minus_auc": round(1.0 - nli_auc, 12),
                                          "exact_equal_1e-12": flip_ok}}

    mb = os.path.getsize(a.model)
    gates = {
        "artifacts_bytes": {"gate": "产物体积 ≤60MB", "measured": mb,
                            "measured_h": "%.2f MiB" % mib(mb),
                            "pass": bool(mb <= GATE_BYTES_LE)},
        "gold37": {"gate": "金标 37 ≥30/37", "measured": G["passed"],
                   "measured_h": G["score"], "pass": bool(G["passed"] >= GATE_GOLD37_GE)},
        "mixed200": {"gate": "混合 200 ≥0.75", "measured": V["acc"],
                     "measured_h": "%d/%d" % (V["hits"], V["n"]),
                     "pass": bool(V["acc"] >= GATE_MIXED200_GE)},
        "nli_guardrail": {"gate": "考卷 NLI 护栏 ≥0.7428", "measured": round(nli_auc, 6),
                          "measured_h": "%.6f" % nli_auc,
                          "pass": bool(nli_auc >= GATE_NLI_GE)},
    }
    n_pass = sum(1 for g in gates.values() if g["pass"])
    res = {"tag": "ft9-ra2-judge-wiring-score",
           "note": "换装后读数；判读口径逐字承 FT-8 出厂件（同一 ONNX、同一共形线）",
           "GATES": gates, "gates_passed": "%d/%d" % (n_pass, len(gates)),
           "ALL_PASS": bool(n_pass == len(gates)),
           "provenance": prov,
           "inputs": {"gold": {"path": a.gold, "sha256": sha256(a.gold), "units": len(gold)},
                      "mixed200": {"path": a.val, "sha256": sha256(a.val), "n": len(val_rows),
                                   "n_pos": int(vy.sum()), "n_neg": int((1 - vy).sum())},
                      "exam": {"path": a.exam, "sha256": sha256(a.exam), "n": len(ex_rows)}},
           "gold37": G, "mixed200": V, "mixed200_geometry": VG,
           "exam_nli_family": nli_block}
    print(json.dumps({"gates_passed": res["gates_passed"], "ALL_PASS": res["ALL_PASS"],
                      "GATES": gates,
                      "gold37": {k: G[k] for k in ("score", "passed", "flip13_subline_pass",
                                                   "score_excl_syn")},
                      "mixed200": {k: V[k] for k in ("acc", "hits", "n", "pos_hits",
                                                    "pos_n", "neg_hits", "neg_n")},
                      "nli_auc": nli_block["aux_auc_ent_vs_contra"],
                      "nli_flip_selfcheck": nli_block["label_flip_selfcheck"],
                      "provenance": prov},
                     ensure_ascii=False, indent=2, sort_keys=True))
    if a.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(a.json_out)), exist_ok=True)
        json.dump(res, open(a.json_out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2, sort_keys=True)
        print("[done] %s" % a.json_out)
    return 0


def do_serve(a) -> int:
    f = JudgeFace(a.model, a.thr, a.vocab_dir)
    prov = f.provenance()
    access_log = a.access_log
    alock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/healthz":
                self._send(200, {"status": "ok", "face": "ft9-ra2-onnx-inproc",
                                 "backend": "onnx-inprocess-direct-load",
                                 "remote_api": "none",
                                 "model_sha256": prov["model"]["sha256"],
                                 "model_mib": prov["model"]["mib"],
                                 "t_lo": f.t_lo, "t_hi": f.t_hi,
                                 "maxlen": f.maxlen, "batch": f.batch})
                return
            self._send(200, {"usage": 'POST /prefilter {"premise": "...", "hypothesis": "..."}',
                             "returns": {"verdict": "reject_word|accept_high|middle",
                                         "cos": "float（权威读数）",
                                         "p_same": "null（未带重标定件，见 p_same_note）",
                                         "elapsed": "seconds"},
                             "frozen_from": "models/ft9/wiring/assets/thresholds_bo4000_s20261022_cf.json"})

        def do_POST(self):
            if self.path != "/prefilter":
                self._send(404, {"error": "not found"}); return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send(400, {"error": "请求体非合法 JSON"}); return
            premise, hypothesis = req.get("premise"), req.get("hypothesis")
            if not isinstance(premise, str) or not isinstance(hypothesis, str) \
                    or not premise.strip() or not hypothesis.strip():
                self._send(400, {"error": "premise/hypothesis 须为非空字符串"}); return
            try:
                out = f.judge(premise, hypothesis)
            except Exception as e:                      # noqa: BLE001
                self._send(502, {"error": "judge: %s" % e}); return
            if access_log:
                rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "action": out["verdict"], "cos": out["cos"],
                       "t_lo": f.t_lo, "t_hi": f.t_hi, "elapsed": out["elapsed"],
                       "premise": premise, "hypothesis": hypothesis}
                with alock:
                    with open(access_log, "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
            self._send(200, out)

        def log_message(self, fmt, *args):
            pass

    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print("ft9-ra2 judge-face on http://%s:%d ｜ backend=onnx-inprocess ｜ "
          "model=%s ｜ t_lo=%.17g t_hi=%.17g ｜ zero-remote"
          % (a.host, a.port, prov["model"]["sha256"][:16], f.t_lo, f.t_hi), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def main() -> int:
    P = argparse.ArgumentParser(description="FT-9 RA-2 判等面接线件（ONNX 进程内嵌直载）")
    P.add_argument("--mode", choices=["selfcheck", "score", "serve"], default="selfcheck")
    P.add_argument("--model", default=DEFAULT_MODEL)
    P.add_argument("--thr", default=DEFAULT_THR)
    P.add_argument("--vocab-dir", default=DEFAULT_VOCAB_DIR)
    P.add_argument("--gold", default=None, help="金标 37（ft7-gold-37.json）")
    P.add_argument("--val", default=None, help="混合 200（ft7-story-val.jsonl）")
    P.add_argument("--exam", default=None, help="考卷（exam-zh-sample2000.jsonl）")
    P.add_argument("--json-out", default=None)
    P.add_argument("--host", default="127.0.0.1")
    P.add_argument("--port", type=int, default=8232)
    P.add_argument("--access-log", default=None, help="append-only 票面台账")
    a = P.parse_args()

    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ.setdefault(k, "2")
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")   # 本面 CPU 恒定，禁碰 GPU

    if a.mode in ("score",):
        miss = [k for k in ("gold", "val", "exam") if not getattr(a, k)]
        if miss:
            raise SystemExit("[fail] score 模式需要 --%s" % " --".join(miss))

    return {"selfcheck": do_selfcheck, "score": do_score, "serve": do_serve}[a.mode](a)


if __name__ == "__main__":
    sys.exit(main())

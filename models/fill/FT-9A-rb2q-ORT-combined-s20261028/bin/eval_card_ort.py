#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FT-5 填卡面考卷·ORT 版（判卷零 LLM；留出 10% 真卡、seat 分层抽样判卷）。

照 eval_card_mnn.py 逐字换引擎（MNN.llm → onnxruntime-genai 0.18）：
抽样（seed 20261018、n=500 九席分层）、宽松 JSON 抽取、九席 driver 式校验器、
对表一致率、widgets5 读数——全部逐字承原件。生成＝贪心（do_sample=False、top_k=1）、
新 token 上限＝decompose 席 320 / 其余 320（照 ship 实参），EOS 自然停、尾部 eos 剔除。
"""
import argparse
import json
import os
import random
from collections import Counter
from pathlib import Path

import onnxruntime_genai as og

HOME = Path(os.environ.get("FT5_HOME", str(Path(__file__).resolve().parent)))
DATA = HOME / "data"
RUNS = HOME / "runs"
SEED = 20261018
SPECIAL_IDS = (32948,)  # 剪枝域 eos（genai_config model.eos_token_id）


def load_jsonl(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines()]


def extract_json(text):
    if not isinstance(text, str):
        return None
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == "\"":
                in_str = False
            continue
        if ch == "\"":
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception:
                    return None
    return None


def _is_str_list(v):
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)


def v_elicitor(obj, form):
    if not isinstance(obj, dict):
        return ["answer 须为 JSON 对象"]
    ps = []
    if not _is_str_list(obj.get("questions")) or not obj.get("questions"):
        ps.append("questions 须为非空字符串列表")
    asm = obj.get("assumptions", [])
    if not isinstance(asm, list) or any(
            not isinstance(a, dict) or not str(a.get("claim", "")).strip() for a in asm):
        ps.append("assumptions 每条须为 {claim: 非空} 对象")
    if [k for k in obj if k not in ("questions", "assumptions")]:
        ps.append("多余顶层键")
    return ps


def v_breakdown(obj, form):
    if not isinstance(obj, dict):
        return ["answer 须为 JSON 对象"]
    ps = []
    ch, leaf = obj.get("children"), obj.get("leaf")
    if not isinstance(ch, list):
        ps.append("children 须为列表")
    else:
        for x in ch:
            if isinstance(x, str):
                ok = bool(x.strip())
            elif isinstance(x, dict):
                ok = (isinstance(x.get("text"), str) and bool(x["text"].strip())
                      and isinstance(x.get("independent_acceptance"), str)
                      and bool(x["independent_acceptance"].strip()))
            else:
                ok = False
            if not ok:
                ps.append("children 项形状坏")
                break
    if not isinstance(leaf, bool):
        ps.append("leaf 须为布尔")
    elif isinstance(ch, list):
        if ch and leaf:
            ps.append("children 非空时 leaf 必为 false")
        if not ch and not leaf:
            ps.append("children 空时 leaf 必为 true")
    if [k for k in obj if k not in ("children", "leaf")]:
        ps.append("多余顶层键")
    return ps


def v_tracer(obj, form):
    if not isinstance(obj, dict):
        return ["answer 须为 JSON 对象"]
    ps = []
    if not _is_str_list(obj.get("condition_slots")):
        ps.append("condition_slots 须为非空字符串列表")
    ss = obj.get("source_sentences")
    if not _is_str_list(ss) or not ss:
        ps.append("source_sentences 须为非空列表")
    if [k for k in obj if k not in ("condition_slots", "source_sentences")]:
        ps.append("多余顶层键")
    return ps


def v_storyteller(obj, form):
    if not (isinstance(obj, dict) and isinstance(obj.get("story"), str)
            and obj["story"].strip()):
        return ["answer 须为 {story: 一句话用户故事} 形"]
    return []


def v_drafter(obj, form):
    if not isinstance(obj, dict):
        return ["answer 须为 JSON 对象"]
    ps = []
    for k in ("criterion", "command"):
        if not isinstance(obj.get(k), str) or not obj[k].strip():
            ps.append(f"{k} 须为非空字符串")
    if obj.get("expected") not in (0, 1):
        ps.append("expected 只能 0 或 1")
    if "note" in obj and not isinstance(obj["note"], str):
        ps.append("note 须为字符串")
    if [k for k in obj if k not in ("criterion", "command", "expected", "note")]:
        ps.append("多余顶层键")
    return ps


def v_acceptance(obj, form):
    if not isinstance(obj, dict):
        return ["answer 须为 JSON 对象"]
    ps = []
    for k in ("criterion", "command"):
        if not isinstance(obj.get(k), str) or not obj[k].strip():
            ps.append(f"{k} 须为非空字符串")
    if obj.get("exit_code") not in (0, 1):
        ps.append("exit_code 只能 0 或 1")
    if [k for k in obj if k not in ("criterion", "command", "exit_code")]:
        ps.append("多余顶层键")
    return ps


CONFLICT_TYPES = ("time", "resource", "contradiction")


def v_conflicts(obj, form):
    if not (isinstance(obj, dict) and isinstance(obj.get("pairs"), list)):
        return ["answer 须为 {pairs: […]} 形"]
    ps = []
    for i, p in enumerate(obj["pairs"], 1):
        if not isinstance(p, dict):
            ps.append(f"pairs 第 {i} 项不是对象")
            continue
        if p.get("type") not in CONFLICT_TYPES:
            ps.append(f"pairs 第 {i} 项 type 不在枚举")
        if not isinstance(p.get("evidence"), str) or not p["evidence"].strip():
            ps.append(f"pairs 第 {i} 项 evidence 非空")
    return ps


def v_recon(obj, form):
    if not (isinstance(obj, dict) and isinstance(obj.get("candidates"), list)):
        return ["answer 须为 {candidates: […]} 形"]
    ps = []
    seen = set()
    for i, c in enumerate(obj["candidates"], 1):
        if not isinstance(c, dict):
            ps.append(f"candidates 第 {i} 项不是对象")
            continue
        if sorted(c.keys()) != ["canonical", "reason", "sentence", "surface"]:
            ps.append(f"candidates 第 {i} 项须恰含四键")
            continue
        if not all(isinstance(c[k], str) and c[k].strip()
                   for k in ("surface", "canonical", "reason", "sentence")):
            ps.append(f"candidates 第 {i} 项四键均须非空字符串")
        pair = (c.get("surface"), c.get("canonical"))
        if pair in seen:
            ps.append(f"candidates 第 {i} 项重复")
        seen.add(pair)
    return ps


VALIDATORS = {"elicitor": v_elicitor, "breakdown": v_breakdown, "tracer": v_tracer,
              "storyteller": v_storyteller, "drafter": v_drafter,
              "acceptance": v_acceptance, "conflicts": v_conflicts, "recon": v_recon}
WIDGETS = ("elicitor", "breakdown", "tracer", "storyteller", "drafter")


def field_agreement(gen_obj, ref_answer):
    ref = extract_json(ref_answer) if isinstance(ref_answer, str) else ref_answer
    if not isinstance(gen_obj, dict) or not isinstance(ref, dict):
        return None
    gk, rk = set(gen_obj), set(ref)
    jac = len(gk & rk) / len(gk | rk) if (gk | rk) else 1.0
    common = gk & rk
    exact = sum(1 for k in common if gen_obj[k] == ref[k])
    return {"key_jaccard": round(jac, 4),
            "val_exact": round(exact / len(common), 4) if common else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--model", required=True, help="ort-int4 件目录")
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--max-new", type=int, default=320)
    ap.add_argument("--decompose-max-new", type=int, default=None)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--out-suffix", default="")
    args = ap.parse_args()
    base_key = "qwen25-05b（ORT GenAI int4 转换件）"
    dec_new = args.decompose_max_new if args.decompose_max_new else args.max_new

    cfg = json.load(open(os.path.join(args.model, "genai_config.json"), encoding="utf-8"))
    eos = int(cfg["model"]["eos_token_id"])
    model = og.Model(args.model)
    tok = og.Tokenizer(model)

    hold = load_jsonl(DATA / "card-holdout.jsonl")
    rng = random.Random(SEED)
    strata = {}
    for r in hold:
        strata.setdefault(r["seat"], []).append(r)
    total = len(hold)
    quota = {k: max(1, round(args.n * len(v) / total)) for k, v in strata.items()}
    sample = []
    for k, v in strata.items():
        sample += v if quota[k] >= len(v) else rng.sample(v, quota[k])

    per_seat = {}
    samples_dump = []
    DONE = [0]
    for r in sample:
        budget = dec_new if r["seat"] == "decompose" else args.max_new
        ids = list(tok.encode(r["input"]))
        params = og.GeneratorParams(model)
        params.set_search_options(do_sample=False, top_k=1, max_length=len(ids) + budget)
        gen = og.Generator(model, params)
        gen.append_tokens(ids)
        while not gen.is_done():
            gen.generate_next_token()
        seq = list(gen.get_sequence(0))
        new_ids = seq[len(ids):]
        if new_ids and new_ids[-1] == eos:
            new_ids = new_ids[:-1]
        gen_text = tok.decode(new_ids)
        DONE[0] += 1
        print("[%d/%d] %s %s" % (DONE[0], len(sample), r["seat"], r["card_id"]), flush=True)
        obj = extract_json(gen_text)
        ok_json = obj is not None
        probs = VALIDATORS[r["seat"]](obj, None) if ok_json and r["seat"] in VALIDATORS else None
        agree = field_agreement(obj, r["answer"]) if ok_json else None
        e = per_seat.setdefault(r["seat"], {"n": 0, "json_ok": 0, "valid": 0,
                                            "agree_jac": [], "agree_exact": []})
        e["n"] += 1
        if ok_json:
            e["json_ok"] += 1
            if probs == []:
                e["valid"] += 1
            if agree:
                e["agree_jac"].append(agree["key_jaccard"])
                if agree["val_exact"] is not None:
                    e["agree_exact"].append(agree["val_exact"])
        if len(samples_dump) < 30:
            samples_dump.append({"seat": r["seat"], "card_id": r["card_id"],
                                 "gen_head": gen_text[:400], "json_ok": ok_json,
                                 "problems": probs})

    def agg(e):
        return {"n": e["n"], "json_ok": e["json_ok"],
                "json_rate": round(e["json_ok"] / e["n"], 4),
                "valid": e["valid"],
                "valid_rate": round(e["valid"] / e["n"], 4),
                "agree_jac_mean": round(sum(e["agree_jac"]) / len(e["agree_jac"]), 4) if e["agree_jac"] else None,
                "agree_exact_mean": round(sum(e["agree_exact"]) / len(e["agree_exact"]), 4) if e["agree_exact"] else None}

    widgets_n = sum(per_seat[s]["n"] for s in WIDGETS if s in per_seat)
    widgets_valid = sum(per_seat[s]["valid"] for s in WIDGETS if s in per_seat)
    widgets_json = sum(per_seat[s]["json_ok"] for s in WIDGETS if s in per_seat)
    out = {"run": args.run, "base": base_key, "sampled": len(sample), "holdout_total": total,
           "gen_budget": {"max_new": args.max_new, "decompose_max_new": dec_new},
           "device": args.device,
           "per_seat": {k: agg(v) for k, v in sorted(per_seat.items())},
           "widgets5": {"n": widgets_n, "json_rate": round(widgets_json / max(widgets_n, 1), 4),
                        "valid_rate": round(widgets_valid / max(widgets_n, 1), 4)},
           "overall_json_rate": round(sum(v["json_ok"] for v in per_seat.values()) / len(sample), 4),
           "samples_head": samples_dump[:10]}
    out_path = HOME / "eval-results" / f"{args.run}-card{args.out_suffix}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "samples_head"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

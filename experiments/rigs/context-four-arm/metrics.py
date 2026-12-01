#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上下文四臂实验：机械汇总面（质量／tokens／墙钟／expand／溢出截断留痕）。

判据住 PREREG.md；本件只求值、零私设阈值：
  * 非劣边际＝因子（2.0）× 臂间SE（合并组内方差 ÷ 平均臂长 的开方）
  * rev2：读数行按 port 维度汇总（ports）；每端口独立非劣裁决；
    跨端口只在两端口同向时成立（不同向＝「不稳」，不判优选）
  * margin_source 必有出处；缺烟雾读数**不许静默当 0**——标 unset 且不出结论
  * 环境错（error_class != ok）不计质量失败，单列（env_error_count）
  * 汇总全部机械现算，不写结论、不替人判优

边界：本件零网络、零模型调用、不改产品码。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

MARGIN_FACTOR = 2.0
DEFAULT_CELL_BUDGET_S = 900
ERROR_CLASS_OK = "ok"
LEGACY_PORT = "default"          # 旧读数行无 port 字段时归入此端口名


def est_tokens(text: str) -> int:
    """一 token 约四字符（照 runtime 侧 est:chars4@1 铭牌；只作估算）。"""
    return max(1, int(math.ceil(len(str(text)) / 4)))


def _mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs) if xs else 0.0


def _var(xs) -> float:
    xs = list(xs)
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def between_arm_se(readings: dict[str, list[float]]) -> float:
    """臂间SE：合并组内方差 ÷ 平均臂长 的开方（一个臂均值的标准误）。

    readings＝{臂: [读数…]}；臂数 < 2 或样本不足时返回 0.0（fail-closed：不臆造边际）。
    msw=0 ⇒ SE=0 ⇒ margin=0——按 PREREG §二（rev2）此为**明示接受**，
    调用方必须把 margin=0 与 margin_source 一起写进冻结件，不得静默。
    """
    arms = {k: list(v) for k, v in (readings or {}).items() if v}
    k = len(arms)
    if k < 2:
        return 0.0
    n_total = sum(len(v) for v in arms.values())
    if n_total - k <= 0:
        return 0.0
    grand = _mean([x for v in arms.values() for x in v])
    ss_within = sum((len(v) - 1) * _var(v) for v in arms.values())
    msw = ss_within / (n_total - k)
    n_bar = n_total / k
    if msw <= 0:
        return 0.0
    return math.sqrt(msw / n_bar)


def noninferiority_margin(readings: dict[str, list[float]], factor: float = MARGIN_FACTOR) -> float:
    """非劣边际＝因子 × 臂间SE（跑前烟雾读数 → 冻结）。msw=0 ⇒ 0（明示接受）。"""
    return factor * between_arm_se(readings)


def _error_class(r: dict) -> str:
    """读数行的 error_class；旧读数行无此字段按 ok 处理（兼容 rev1）。"""
    return str(r.get("error_class") or ERROR_CLASS_OK)


def _tokens_of(r: dict) -> int:
    """tokens 读数：优先 tokens（结构口径），缺则 tokens_est（跑批口径），缺则 0。"""
    v = r.get("tokens", r.get("tokens_est", 0))
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _agg(rows) -> dict:
    """一组读数行的机械汇总（质量只数 error_class=ok 的行；环境错单列）。"""
    slot = {
        "n": 0,
        "n_ok": 0,
        "quality_pass_count": 0,
        "quality_pass_rate": None,
        "env_error_count": 0,
        "error_classes": {},
        "tokens_total": 0,
        "tokens_mean": 0.0,
        "wall_clock_s_total": 0.0,
        "wall_clock_s_mean": 0.0,
        "expand_count_total": 0,
        "expand_count_mean": 0.0,
        "overflow_count": 0,
        "truncation_untraced": 0,
        "overflow_traced": 0,
        "budget_violation_count": 0,
    }
    for r in rows:
        slot["n"] += 1
        ec = _error_class(r)
        slot["error_classes"][ec] = slot["error_classes"].get(ec, 0) + 1
        if ec != ERROR_CLASS_OK:
            slot["env_error_count"] += 1        # 环境错不计质量失败，汇总单列
        else:
            slot["n_ok"] += 1
            if r.get("quality_pass"):
                slot["quality_pass_count"] += 1
        slot["tokens_total"] += _tokens_of(r)
        slot["wall_clock_s_total"] += float(r.get("wall_clock_s", 0.0))
        slot["expand_count_total"] += int(r.get("expand_count", 0))
        if r.get("overflow"):
            slot["overflow_count"] += 1
            if r.get("truncation_traced"):
                slot["overflow_traced"] += 1
            else:
                slot["truncation_untraced"] += 1
        budget = r.get("budget")
        if budget is not None and _tokens_of(r) > int(budget):
            slot["budget_violation_count"] += 1
    n = slot["n"]
    n_ok = slot["n_ok"]
    slot["quality_pass_rate"] = (slot["quality_pass_count"] / n_ok) if n_ok else None
    slot["tokens_mean"] = slot["tokens_total"] / n if n else 0.0
    slot["wall_clock_s_mean"] = slot["wall_clock_s_total"] / n if n else 0.0
    slot["expand_count_mean"] = slot["expand_count_total"] / n if n else 0.0
    return slot


def summarize(runs) -> dict:
    """机械汇总：逐臂（arms，兼容 rev1）＋逐端口（ports，rev2）。

    quality_pass_rate 只由 error_class=ok 的行现算；全环境错时为 null（不出假 0）。
    """
    runs = list(runs)
    per_port_rows: dict[str, list] = {}
    by_arm: dict[str, list] = {}
    for r in runs:
        per_port_rows.setdefault(str(r.get("port") or LEGACY_PORT), []).append(r)
        by_arm.setdefault(r["arm"], []).append(r)
    per_arm = {arm: _agg(rows) for arm, rows in by_arm.items()}
    ports = {}
    for port, rows in sorted(per_port_rows.items()):
        slot = _agg(rows)
        by_arm_port: dict[str, list] = {}
        for r in rows:
            by_arm_port.setdefault(r["arm"], []).append(r)
        slot["arms"] = {arm: _agg(arm_rows) for arm, arm_rows in sorted(by_arm_port.items())}
        ports[port] = slot
    return {
        "n_runs": len(runs),
        "arms": per_arm,
        "ports": ports,
        "token_estimator": "chars4@1",
        "note": "机械现算；不含结论与优选判断。环境错单列，不计质量失败。",
    }


def _port_verdicts(port_rows, reference_arm: str, margin: float) -> dict:
    """单端口非劣裁决：某臂通过率 ≥ 参考臂通过率 − 该端口边际 ⇒ 非劣。"""
    by_arm: dict[str, list] = {}
    for r in port_rows:
        by_arm.setdefault(r["arm"], []).append(r)
    slot_of = {arm: _agg(rows) for arm, rows in by_arm.items()}
    ref = slot_of.get(reference_arm)
    if ref is None or ref["quality_pass_rate"] is None:
        return {"error": f"参考臂 {reference_arm} 在本端口无有效读数", "arms": {}}
    ref_rate = ref["quality_pass_rate"]
    verdicts = {}
    for arm, slot in sorted(slot_of.items()):
        rate = slot["quality_pass_rate"]
        if rate is None:
            verdicts[arm] = {
                "n": slot["n"], "n_ok": slot["n_ok"],
                "quality_pass_rate": None,
                "verdict": "no_valid_reads",
                "note": "全环境错，无有效质量读数，不出非劣结论",
            }
            continue
        lower = ref_rate - margin
        verdicts[arm] = {
            "n": slot["n"],
            "n_ok": slot["n_ok"],
            "env_error_count": slot["env_error_count"],
            "quality_pass_rate": rate,
            "reference_rate": ref_rate,
            "margin": margin,
            "lower_bound": lower,
            "noninferior": bool(rate >= lower),
            "note": "参考臂" if arm == reference_arm else "",
        }
    return {"arms": verdicts}


def judge_noninferiority(runs, reference_arm: str = "A", margins=None,
                         margin_source: str = None) -> dict:
    """每端口独立非劣裁决＋跨端口裁决（rev2）。

    margins：None＝未冻结（标 unset，不出任何非劣结论——不许静默当 0）；
             标量＝两端口共用；dict＝{端口: 边际}（烟雾读数按端口分别算的冻结形）。
    cross_port（对候选臂）：两端口同向 ⇒ 该方向成立；不同向 ⇒ 「不稳」，不判优选；
    端口不足 2 ⇒ insufficient_ports，不判优选。
    """
    runs = [r for r in runs]
    if margins is None:
        return {
            "reference_arm": reference_arm,
            "margin": None,
            "margin_source": margin_source or "unset",
            "verdict": "unset",
            "cross_port": {},
            "note": ("缺烟雾读数或边际未冻结：不出非劣结论"
                     "（fail-closed，不许静默当 0）。"),
        }
    per_port_rows: dict[str, list] = {}
    for r in runs:
        per_port_rows.setdefault(str(r.get("port") or LEGACY_PORT), []).append(r)
    margins_by_port = {}
    for port in sorted(per_port_rows):
        m = margins.get(port) if isinstance(margins, dict) else margins
        margins_by_port[port] = m
    ports_out = {}
    for port, rows in sorted(per_port_rows.items()):
        m = margins_by_port[port]
        if m is None:
            ports_out[port] = {"margin": None, "verdict": "unset",
                               "note": "该端口无冻结边际，不出非劣结论"}
            continue
        v = _port_verdicts(rows, reference_arm, float(m))
        ports_out[port] = {"margin": float(m), "arms": v["arms"]}

    # 跨端口：只对候选臂（非参考臂）聚合两端口方向。
    candidate_arms = sorted({r["arm"] for r in runs if r["arm"] != reference_arm})
    cross = {}
    for arm in candidate_arms:
        flags = {}
        for port, pv in ports_out.items():
            arm_v = (pv.get("arms") or {}).get(arm)
            if arm_v and arm_v.get("noninferior") is not None:
                flags[port] = bool(arm_v["noninferior"])
        if len(flags) < 2:
            cross[arm] = {"direction": "insufficient_ports",
                          "ports": flags,
                          "note": "端口不足 2，不判优选"}
        elif all(flags.values()):
            cross[arm] = {"direction": "noninferior", "ports": flags,
                          "note": "两端口同向非劣"}
        elif not any(flags.values()):
            cross[arm] = {"direction": "inferior", "ports": flags,
                          "note": "两端口同向劣后"}
        else:
            cross[arm] = {"direction": "unstable", "ports": flags,
                          "note": "两端口不同向：记「不稳」，不判优选、不补跑"}
    return {
        "reference_arm": reference_arm,
        "margin_source": margin_source or "unset",
        "margins_by_port": margins_by_port,
        "ports": ports_out,
        "cross_port": cross,
        "verdict": "ok",
        "note": "跨端口结论只在两端口同向时成立；不同向＝不稳，不判优选。",
    }


def load_smoke_file(path) -> tuple[dict, str]:
    """读 SMOKE.json → (margins_by_port, margin_source)。

    支持两形：
      rev2 形：{"margin_source": …, "margins_by_port": {端口: 边际, …}, …}
      rev1 兼容形：{臂: [读数…]}（单一读数集 ⇒ 全端口共用 2×臂间SE）
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "margins_by_port" in data:
        source = str(data.get("margin_source") or f"smoke:{path}")
        return {str(k): float(v) for k, v in data["margins_by_port"].items()}, source
    if isinstance(data, dict) and data and all(isinstance(v, list) for v in data.values()):
        # rev1 兼容：扁平 {臂: [读数…]}（由 main 现算 2×臂间SE，全端口共用）
        return {}, f"smoke:{path}:legacy"
    raise ValueError(f"SMOKE 文件格式不认识：{path}")


def load_runs(path) -> list[dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="上下文四臂：机械汇总（按端口汇总＋每端口非劣）")
    ap.add_argument("--runs", required=True, help="跑批读数 JSONL")
    ap.add_argument("--out", default=None, help="汇总输出路径（JSON）")
    ap.add_argument("--reference-arm", default="A")
    ap.add_argument("--margin", type=float, default=None,
                    help="非劣边际（全端口共用）；缺省＝由 --smoke 按端口取")
    ap.add_argument("--smoke", default=None,
                    help="SMOKE.json：rev2 形 {margin_source, margins_by_port}，或 rev1 形 {臂: [读数…]}")
    args = ap.parse_args(argv)

    runs = load_runs(args.runs)
    summary = summarize(runs)
    margin_source = None
    margins = None
    if args.margin is not None:
        margins = args.margin
        margin_source = "cli:--margin"
    elif args.smoke:
        by_port, margin_source = load_smoke_file(args.smoke)
        if by_port:
            margins = by_port
        else:
            # rev1 兼容形：现算一个边际，全端口共用
            readings = json.loads(Path(args.smoke).read_text(encoding="utf-8"))
            margins = noninferiority_margin(readings)
    if margins is None:
        # fail-closed：缺边际不许静默当 0——标 unset 且不出结论。
        summary["noninferiority"] = judge_noninferiority(
            runs, args.reference_arm, margins=None, margin_source=None)
        print("警告：未给 --margin 且无 --smoke：非劣裁决 unset，不出结论（不许静默当 0）。",
              file=sys.stderr)
    else:
        summary["noninferiority"] = judge_noninferiority(
            runs, args.reference_arm, margins=margins, margin_source=margin_source)
    text = json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

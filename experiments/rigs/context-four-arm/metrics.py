#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上下文四臂实验备料批：机械汇总面（质量／tokens／墙钟／expand／溢出截断留痕）。

判据住 PREREG.md；本件只求值、零私设阈值：
  * 非劣边际＝因子（2.0）× 臂间SE（合并组内方差 ÷ 平均臂长 的开方）
  * 臂间SE只由**跑前烟雾读数**算，读数进本件即冻结
  * 汇总全部机械现算，不写结论、不替人判优

边界：不跑真模型、不调外部服务、不改产品码。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

MARGIN_FACTOR = 2.0
DEFAULT_CELL_BUDGET_S = 900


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
    """非劣边际＝因子 × 臂间SE（跑前烟雾读数 → 冻结）。"""
    return factor * between_arm_se(readings)


def summarize(runs) -> dict:
    """逐臂机械汇总：质量通过率／tokens／墙钟／expand／溢出与截断留痕。"""
    per_arm: dict[str, dict] = {}
    for r in runs:
        arm = r["arm"]
        slot = per_arm.setdefault(arm, {
            "n": 0,
            "quality_pass_count": 0,
            "quality_pass_rate": 0.0,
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
        })
        slot["n"] += 1
        if r.get("quality_pass"):
            slot["quality_pass_count"] += 1
        slot["tokens_total"] += int(r.get("tokens", 0))
        slot["wall_clock_s_total"] += float(r.get("wall_clock_s", 0.0))
        slot["expand_count_total"] += int(r.get("expand_count", 0))
        if r.get("overflow"):
            slot["overflow_count"] += 1
            if r.get("truncation_traced"):
                slot["overflow_traced"] += 1
            else:
                slot["truncation_untraced"] += 1
        budget = r.get("budget")
        if budget is not None and int(r.get("tokens", 0)) > int(budget):
            slot["budget_violation_count"] += 1
    for arm, slot in per_arm.items():
        n = slot["n"]
        slot["quality_pass_rate"] = (slot["quality_pass_count"] / n) if n else 0.0
        slot["tokens_mean"] = slot["tokens_total"] / n if n else 0.0
        slot["wall_clock_s_mean"] = slot["wall_clock_s_total"] / n if n else 0.0
        slot["expand_count_mean"] = slot["expand_count_total"] / n if n else 0.0
    return {
        "n_runs": len(list(runs)),
        "arms": per_arm,
        "token_estimator": "chars4@1",
        "note": "机械现算；不含结论与优选判断。",
    }


def judge_noninferiority(runs, reference_arm: str, margin: float) -> dict:
    """非劣判定：某臂通过率 ≥ 参考臂通过率 − 边际 ⇒ 非劣。参考臂自身恒非劣。"""
    summary = summarize(runs)
    arms = summary["arms"]
    ref = arms.get(reference_arm)
    if ref is None:
        return {"error": f"参考臂 {reference_arm} 无读数", "arms": {}}
    ref_rate = ref["quality_pass_rate"]
    verdicts = {}
    for arm, slot in arms.items():
        rate = slot["quality_pass_rate"]
        lower = ref_rate - margin
        verdicts[arm] = {
            "n": slot["n"],
            "quality_pass_rate": rate,
            "reference_rate": ref_rate,
            "margin": margin,
            "lower_bound": lower,
            "noninferior": bool(rate >= lower),
            "note": "参考臂" if arm == reference_arm else "",
        }
    return {
        "reference_arm": reference_arm,
        "margin": margin,
        "arms": verdicts,
        "all_noninferior": all(v["noninferior"] for v in verdicts.values()),
    }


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
    ap = argparse.ArgumentParser(description="上下文四臂：机械汇总")
    ap.add_argument("--runs", required=True, help="跑批读数 JSONL")
    ap.add_argument("--out", default=None, help="汇总输出路径（JSON）")
    ap.add_argument("--reference-arm", default="A")
    ap.add_argument("--margin", type=float, default=None,
                    help="非劣边际；缺省＝由 --smoke 读数算 2×臂间SE")
    ap.add_argument("--smoke", default=None, help="跑前烟雾读数 JSON（{臂: [读数…]}）")
    args = ap.parse_args(argv)

    runs = load_runs(args.runs)
    summary = summarize(runs)
    margin = args.margin
    if margin is None:
        readings = json.loads(Path(args.smoke).read_text(encoding="utf-8")) if args.smoke else {}
        margin = noninferiority_margin(readings)
    summary["noninferiority"] = judge_noninferiority(runs, args.reference_arm, margin)
    text = json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
